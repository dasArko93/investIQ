# PATH_FIX: ensure root imports work when Streamlit executes page scripts from the pages folder
import io
import os
import sys
import zipfile
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import pandas as pd
import streamlit as st
from datetime import datetime
from pathlib import Path
from sqlalchemy import func
from database.db import SessionLocal, DATA_DIR, DATABASE_URL, engine
from database.models import (
    Holding, 
    PriceHistory, 
    TrendSnapshot,
    PortfolioSnapshot,
    Watchlist,
    Alert,
    StockMaster,
    Metadata,
    MFHolding
)
from utils.page_utils import render_sidebar
from services.mf_holding_service import MFHoldingService

# Set up Streamlit Page
st.set_page_config(page_title="InvestIQ - Database Admin", page_icon="⚙️", layout="wide", initial_sidebar_state="expanded")
from utils.page_utils import require_auth, safe_get_secret
require_auth()
render_sidebar()


# ─────────────────────────────────────────────────────────────────────────────
# Helper: serialise MF holding pattern session-state → ZIP of CSVs
# ─────────────────────────────────────────────────────────────────────────────
def build_mf_zip() -> bytes | None:
    """
    Reads st.session_state['mf_holdings'] (dict of {fund_name: DataFrame})
    and returns a ZIP file in memory containing one CSV per fund.
    Returns None if there is no MF data loaded.
    """
    mf_data: dict = st.session_state.get("mf_holdings", {})
    if not mf_data:
        return None

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fund_name, df in mf_data.items():
            # Sanitise fund name to make a safe filename
            safe_name = "".join(c if c.isalnum() or c in " _-" else "_" for c in fund_name).strip()
            csv_bytes = df.to_csv(index=False).encode("utf-8")
            zf.writestr(f"{safe_name}.csv", csv_bytes)
    return buf.getvalue()


st.title("⚙️ Database Admin & Operations")
st.write("Monitor database records, download backups, configure cloud persistence, and perform maintenance or reset operations.")
st.divider()

# Helper function to get current counts of database records
def get_db_stats():
    # Guarantee that all tables exist before querying statistics
    from database.models import Base
    Base.metadata.create_all(bind=engine)
    
    db = SessionLocal()
    try:
        from sqlalchemy import func
        latest_date = db.query(func.max(Holding.snapshot_date)).scalar()
        unique_stocks = 0
        if latest_date:
            unique_stocks = db.query(Holding).filter(Holding.snapshot_date == latest_date).count()

        stats = {
            "Holdings (Total Records)": db.query(Holding).count(),
            "Unique Stocks (Current)": unique_stocks,
            "Trend Snapshots": db.query(TrendSnapshot).count(),
            "Portfolio Snapshots": db.query(PortfolioSnapshot).count(),
            "Stock Universe Master": db.query(StockMaster).count(),
            "Price History Cache": db.query(PriceHistory).count(),
            "Watchlist": db.query(Watchlist).count(),
            "Alerts": db.query(Alert).count(),
            "System Metadata": db.query(Metadata).count(),
            "MF Holdings (Total Records)": db.query(MFHolding).count()
        }
        return stats
    except Exception as e:
        st.error(f"Error fetching database statistics: {e}")
        return {}
    finally:
        db.close()

# Define tabs
tab_status, tab_backup, tab_cloud, tab_maintenance = st.tabs([
    "📊 Database Status", 
    "💾 Backup & Restore", 
    "☁️ Cloud Persistence", 
    "🧹 Maintenance & Reset"
])

# -------------------------------------------------------------
# TAB 1: Database Status
# -------------------------------------------------------------
with tab_status:
    st.subheader("Current Database Summary")
    stats = get_db_stats()
    if stats:
        cols = st.columns(5)
        cols[0].metric("Unique Stocks (Current Holdings)", f"{stats['Unique Stocks (Current)']:,}")
        cols[1].metric("Stock Universe Master", f"{stats['Stock Universe Master']:,}")
        cols[2].metric("Price History Cache", f"{stats['Price History Cache']:,}")
        cols[3].metric("Watchlists & Alerts", f"{stats['Watchlist'] + stats['Alerts']:,}")
        cols[4].metric("MF Holdings Records", f"{stats['MF Holdings (Total Records)']:,}")
    else:
        st.warning("Could not retrieve database status. Verify database connectivity.")
        
    st.divider()
    
    st.subheader("📅 Holdings Snapshots Summary")
    db = SessionLocal()
    try:
        snapshots = db.query(
            Holding.snapshot_date.label('date'),
            func.count(Holding.id).label('count')
        ).group_by(Holding.snapshot_date).order_by(Holding.snapshot_date.desc()).all()
        
        if snapshots:
            st.markdown(f"Found {len(snapshots)} snapshot(s):")
            for snap_date, count in snapshots:
                st.markdown(f"📌 **{snap_date}** - {count} holdings records")
        else:
            st.info("No snapshots found. Upload a holdings file in the Portfolio page to create your first snapshot.")
    finally:
        db.close()

# -------------------------------------------------------------
# TAB 2: Backup & Restore
# -------------------------------------------------------------
with tab_backup:
    st.subheader("Local Database Backup & Restore")
    
    is_sqlite = DATABASE_URL is None or DATABASE_URL.startswith("sqlite")
    
    if not is_sqlite:
        st.info("💡 **Active Database Type:** PostgreSQL Cloud Database")
        st.success("You are connected to a remote database. Data is persistently stored in the cloud and will not reset on inactivity.")
    else:
        st.info(
            "💡 **Active Database Type:** Local File-Based SQLite\n\n"
            "InvestIQ is currently using a local SQLite file (`data/investiq.db`). "
            "To prevent data loss on restarts or across devices, enable **Automated Google Drive Cloud Sync** below."
        )

        # ── Automated Google Drive Cloud Sync ─────────────────────────────────
        st.markdown("### ☁️ Automated Google Drive Cloud Sync (`investiq_backup.db`)")
        st.caption(
            "Automatically saves `investiq_backup.db` to your Google Drive whenever new holdings are uploaded, "
            "and automatically fetches the latest database when a new session starts."
        )

        from services.google_drive_service import GoogleDriveService
        gdrive_cfg = GoogleDriveService.get_config()
        gdrive_conn = GoogleDriveService.test_connection()

        if gdrive_conn.get("status") == "connected":
            st.success(f"🟢 **Google Drive Sync Active:** Connected to folder `{gdrive_conn.get('folder_name')}` (ID: `{gdrive_conn.get('folder_id')}`)")
            gd_stat_c1, gd_stat_c2, gd_stat_c3 = st.columns([1.5, 1.2, 1.3])
            with gd_stat_c1:
                if gdrive_conn.get("backup_found"):
                    b_meta = gdrive_conn["backup_meta"]
                    b_size = round(int(b_meta.get("size", 0)) / 1024, 1)
                    st.info(f"💾 **Cloud Backup Available:** `investiq_backup.db` ({b_size} KB)\n\n*Modified: {b_meta.get('modifiedTime', 'N/A')}*")
                else:
                    st.info("ℹ️ No `investiq_backup.db` found in folder yet. Click below to push your current database.")
            with gd_stat_c2:
                if st.button("☁️ Push Backup to Drive Now", type="primary", width="stretch", key="gdrive_admin_backup_btn"):
                    with st.spinner("Uploading investiq_backup.db to Google Drive..."):
                        b_res = GoogleDriveService.auto_backup_db()
                        if b_res.get("status") == "success":
                            st.success(f"✅ Successfully backed up {b_res.get('size_kb')} KB to Drive!")
                            st.rerun()
                        else:
                            st.error(f"Backup failed: {b_res.get('message')}")
            with gd_stat_c3:
                if st.button("🔄 Restore from Drive Now", width="stretch", key="gdrive_admin_restore_btn"):
                    with st.spinner("Fetching and restoring investiq_backup.db from Google Drive..."):
                        r_res = GoogleDriveService.auto_restore_db(force=True)
                        if r_res.get("status") == "restored":
                            st.success(r_res.get("message"))
                            st.rerun()
                        elif r_res.get("status") == "error":
                            st.error(f"Restore failed: {r_res.get('message')}")
                        else:
                            st.info(r_res.get("message", "Already up to date."))
        else:
            st.warning("⚪ **Google Drive Auto-Sync: Not Configured**")
            st.caption(gdrive_conn.get("message", "Credentials or Folder ID missing."))

        with st.expander("⚙️ Configure Google Drive Cloud Sync Settings", expanded=(gdrive_conn.get("status") != "connected")):
            sa_path = GoogleDriveService.resolve_service_account_file(gdrive_cfg.get("service_account_file"))
            sa_email = ""
            source_desc = ""

            if sa_path and sa_path.exists():
                try:
                    import json
                    with open(sa_path, "r", encoding="utf-8") as f:
                        sa_email = json.load(f).get("client_email", "")
                        source_desc = f"loaded from `config/gdrive/{sa_path.name}`"
                except Exception:
                    pass
            elif gdrive_cfg.get("service_account_json_raw"):
                try:
                    import json
                    sa_info = json.loads(gdrive_cfg["service_account_json_raw"])
                    sa_email = sa_info.get("client_email", "")
                    source_desc = "loaded from Streamlit Secrets (`st.secrets`)"
                except Exception:
                    pass

            if sa_email:
                st.info(f"🔑 **Service Account Active:** `{sa_email}` *({source_desc})*\n\n*Ensure your Google Drive folder is shared with this email with **Editor** permission.*")
            elif sa_path and sa_path.exists():
                st.info(f"🔑 **Service Account:** Loaded from `config/gdrive/{sa_path.name}`")
            else:
                st.warning("⚠️ **No Service Account Key Found:** Upload your JSON key below or configure it in Streamlit Cloud Secrets.")

            # Direct Upload Option (Essential for Streamlit Cloud and quick setup)
            if "gdrive_sa_uploader_key" not in st.session_state:
                st.session_state["gdrive_sa_uploader_key"] = 0
            sa_upload = st.file_uploader(
                "📤 Upload Service Account Key File (.json)",
                type=["json"],
                help="Upload your Google Cloud service account JSON key file directly.",
                key=f"gdrive_sa_file_uploader_admin_{st.session_state['gdrive_sa_uploader_key']}"
            )
            if sa_upload is not None:
                try:
                    content_str = sa_upload.getvalue().decode("utf-8")
                    ok, msg = GoogleDriveService.save_service_account_json(content_str)
                    if ok:
                        st.session_state["gdrive_sa_upload_msg"] = f"✅ {msg}"
                        st.session_state["gdrive_sa_upload_err"] = None
                    else:
                        st.session_state["gdrive_sa_upload_err"] = f"❌ {msg}"
                        st.session_state["gdrive_sa_upload_msg"] = None
                except Exception as ex:
                    st.session_state["gdrive_sa_upload_err"] = f"Failed processing uploaded key: {ex}"
                    st.session_state["gdrive_sa_upload_msg"] = None
                st.session_state["gdrive_sa_uploader_key"] += 1
                st.rerun()

            if st.session_state.get("gdrive_sa_upload_msg"):
                st.success(st.session_state.pop("gdrive_sa_upload_msg"))
            if st.session_state.get("gdrive_sa_upload_err"):
                st.error(st.session_state.pop("gdrive_sa_upload_err"))

            col_fid, col_opts = st.columns([1.5, 1.5])
            with col_fid:
                gdrive_folder_id = st.text_input(
                    "Google Drive Folder ID",
                    value=gdrive_cfg.get("folder_id", ""),
                    placeholder="e.g. 1atBhonsk_qdG7KW9zShYCppmtWYvxAmO",
                    help="The alphanumeric ID at the end of your Google Drive folder URL.",
                    key="gdrive_folder_id_input"
                )
            with col_opts:
                auto_backup_chk = st.checkbox(
                    "Auto-backup DB when new holdings are uploaded",
                    value=gdrive_cfg.get("auto_backup_enabled", True),
                    key="gdrive_auto_backup_chk"
                )
                auto_restore_chk = st.checkbox(
                    "Auto-restore DB on new session startup",
                    value=gdrive_cfg.get("auto_restore_enabled", True),
                    key="gdrive_auto_restore_chk"
                )

            if st.button("💾 Save Google Drive Settings", type="primary", width="stretch", key="save_gdrive_settings_btn"):
                saved = GoogleDriveService.save_config(
                    folder_id=gdrive_folder_id,
                    auto_backup=auto_backup_chk,
                    auto_restore=auto_restore_chk
                )
                if saved:
                    st.success("✅ Google Drive settings saved successfully!")
                    st.rerun()
                else:
                    st.error("Failed to save settings.")

            st.write("")
            # Streamlit Cloud Permanent Secrets Accordion
            with st.expander("☁️ Streamlit Community Cloud: How to keep credentials permanently configured", expanded=False):
                st.markdown(
                    "When deployed to **Streamlit Community Cloud**, uploaded files may be reset if the cloud container restarts. "
                    "To make your Google Drive sync **permanent** across all cloud restarts:\n\n"
                    "1. Open your app on **[share.streamlit.io](https://share.streamlit.io)**.\n"
                    "2. In the app menu (`...`), click **Settings** → **Secrets**.\n"
                    "3. Paste the TOML block below and click **Save**:"
                )
                st.code(GoogleDriveService.generate_streamlit_secrets_toml(), language="toml")

        st.divider()
        st.markdown("### 📥 Manual File Download & Restore")
        col_back, col_rest, col_email = st.columns(3)
        
        with col_back:
            st.markdown("### 📤 Download Backup")
            st.write("Save your current database state (holdings, universe, and alerts) to your computer.")
            
            db_path = DATA_DIR / "investiq.db"
            if db_path.exists():
                try:
                    with open(db_path, "rb") as f:
                        db_bytes = f.read()
                    st.download_button(
                        label="📥 Download Database Backup File (.db)",
                        data=db_bytes,
                        file_name=f"investiq_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db",
                        mime="application/octet-stream",
                        width='stretch'
                    )
                    st.caption(f"File path: `data/investiq.db` | Size: {len(db_bytes)/1024:.2f} KB")

                    # ── MF Holding Pattern ZIP download ───────────────────────
                    mf_zip_bytes = build_mf_zip()
                    if mf_zip_bytes:
                        st.download_button(
                            label="📊 Download MF Holding Pattern Backup (.zip)",
                            data=mf_zip_bytes,
                            file_name=f"mf_holding_pattern_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip",
                            mime="application/zip",
                            width='stretch',
                            key="mf_download_backup",
                        )
                        n_funds = len(st.session_state.get("mf_holdings", {}))
                        st.caption(f"Contains **{n_funds}** fund CSV(s) | Size: {len(mf_zip_bytes)/1024:.2f} KB")
                    else:
                        st.info(
                            "📊 No MF holding pattern data loaded. "
                            "Upload fund files in **MF Holding Pattern** to include them in the backup."
                        )
                except Exception as e:
                    st.error(f"Error reading SQLite file: {e}")
            else:
                st.warning("Database file not found on disk yet. It will be initialized on first write.")
                
        with col_rest:
            st.markdown("### 📥 Restore Backup")
            st.write("Upload a previously downloaded SQLite `.db` backup file to restore all database tables.")
            
            uploaded_file = st.file_uploader("Upload .db Backup File", type=["db"])
            if uploaded_file is not None:
                st.warning("⚠️ **Warning:** Restoring a backup will completely overwrite your current database. This cannot be undone.")
                if st.button("🔥 Confirm & Overwrite Database", type="primary", width='stretch'):
                    try:
                        # Close any active connections before replacing the SQLite file
                        engine.dispose()
                        
                        db_path = DATA_DIR / "investiq.db"
                        with open(db_path, "wb") as f:
                            f.write(uploaded_file.getbuffer())
                            
                        # Ensure all tables exist and conform to our models schema
                        from database.models import Base
                        from sqlalchemy import inspect, text
                        try:
                            inspector = inspect(engine)
                            for table_name, table_obj in Base.metadata.tables.items():
                                if table_name in inspector.get_table_names():
                                    db_cols = {col["name"] for col in inspector.get_columns(table_name)}
                                    model_cols = {col.name for col in table_obj.columns}
                                    if not model_cols.issubset(db_cols):
                                        with engine.begin() as conn:
                                            if engine.dialect.name == "sqlite":
                                                conn.execute(text(f"DROP TABLE IF EXISTS {table_name}"))
                                            else:
                                                conn.execute(text(f"DROP TABLE IF EXISTS {table_name} CASCADE"))
                        except Exception:
                            pass
                            
                        Base.metadata.create_all(bind=engine)
                            
                        st.success("✅ Database restored and validated successfully! Reloading portal...")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Failed to restore SQLite file: {e}")

            st.divider()
            st.write("Or restore **Mutual Fund Holding Patterns** from a previously downloaded `.zip` backup.")
            uploaded_mf_zip = st.file_uploader("Upload MF Backup File (.zip)", type=["zip"], key="mf_zip_uploader")
            if uploaded_mf_zip is not None:
                st.warning("⚠️ **Warning:** Restoring this backup will replace current mutual fund holding data. This cannot be undone.")
                if st.button("📊 Confirm & Restore MF Holdings", type="primary", width='stretch', key="mf_zip_restore_btn"):
                    try:
                        with st.spinner("Restoring MF Holdings..."):
                            MFHoldingService.clear_all_from_db()
                            loaded, errors = MFHoldingService.process_zip_file(uploaded_mf_zip)
                            if loaded:
                                # Synchronize session state
                                st.session_state["mf_holdings"] = MFHoldingService.load_from_db()
                                st.success(f"✅ Successfully restored **{loaded}** fund(s) from ZIP backup!")
                            for err in errors:
                                st.error(err)
                            if not errors:
                                st.rerun()
                    except Exception as e:
                        st.error(f"Failed to restore MF Holdings ZIP: {e}")

        with col_email:
            st.markdown("### 📧 Email Backup")
            st.write("Send a backup of your database directly to your inbox.")
            
            from database.repositories.metadata_repository import MetadataRepository
            
            smtp_server_val = MetadataRepository.get("SMTP_SERVER") or safe_get_secret("SMTP_SERVER", "")
            smtp_port_val = MetadataRepository.get("SMTP_PORT") or safe_get_secret("SMTP_PORT", "")
            smtp_user_val = MetadataRepository.get("SMTP_USER") or safe_get_secret("SMTP_USER", "")
            recipient_email_val = MetadataRepository.get("RECIPIENT_EMAIL") or safe_get_secret("RECIPIENT_EMAIL", "arko686@gmail.com")
            smtp_pwd_stored = MetadataRepository.get("SMTP_PASSWORD") or safe_get_secret("SMTP_PASSWORD", "")
            
            with st.expander("⚙️ Configure SMTP Email Settings"):
                smtp_server = st.text_input("SMTP Server", value=smtp_server_val, key="smtp_server_input")
                smtp_port = st.text_input("SMTP Port", value=smtp_port_val, key="smtp_port_input")
                smtp_user = st.text_input("Sender Email", value=smtp_user_val, key="smtp_user_input")
                smtp_password = st.text_input("Sender Password / App Password", type="password", value=smtp_pwd_stored, key="smtp_pwd_input")
                recipient_email = st.text_input("Recipient Email", value=recipient_email_val, key="smtp_rec_input")
                
                if st.button("💾 Save Settings", width='stretch', key="save_smtp_settings"):
                    MetadataRepository.set("SMTP_SERVER", smtp_server)
                    MetadataRepository.set("SMTP_PORT", smtp_port)
                    MetadataRepository.set("SMTP_USER", smtp_user)
                    if smtp_password:
                        MetadataRepository.set("SMTP_PASSWORD", smtp_password)
                    MetadataRepository.set("RECIPIENT_EMAIL", recipient_email)
                    st.success("SMTP settings saved!")
                    st.rerun()
            
            db_path = DATA_DIR / "investiq.db"
            btn_disabled = not (smtp_user_val and recipient_email_val and db_path.exists())
            
            if st.button("📨 Send Backup to Email", type="primary", width='stretch', disabled=btn_disabled, key="send_backup_email_btn"):
                from services.email_service import EmailService
                smtp_password_active = smtp_pwd_stored if not smtp_password else smtp_password
                if not smtp_password_active:
                    st.error("Please configure the SMTP Sender Password first.")
                else:
                    # ── Build optional MF ZIP attachment ─────────────────────
                    extra_attachments = []
                    mf_zip_bytes = build_mf_zip()
                    if mf_zip_bytes:
                        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                        extra_attachments.append(
                            (f"mf_holding_pattern_{ts}.zip", mf_zip_bytes, "zip")
                        )

                    with st.spinner("Sending backup email..."):
                        success, msg = EmailService.send_backup_email(
                            smtp_server=smtp_server_val,
                            smtp_port=smtp_port_val,
                            smtp_user=smtp_user_val,
                            smtp_password=smtp_password_active,
                            recipient_email=recipient_email_val,
                            db_path=db_path,
                            extra_attachments=extra_attachments if extra_attachments else None,
                        )
                        if success:
                            st.success(msg)
                        else:
                            st.error(msg)

# -------------------------------------------------------------
# TAB 3: Cloud Persistence Guide
# -------------------------------------------------------------
with tab_cloud:
    st.subheader("☁️ Permanent Cloud Database Persistence")
    st.write(
        "To avoid manual backup/restore steps, you can connect InvestIQ to a permanent cloud database. "
        "A free PostgreSQL instance (from Neon, Supabase, or Aiven) is ideal for this application."
    )
    
    st.markdown(
        """
        ### Step-by-Step Setup Guide
        
        1. **Deploy a Free Postgres Database:**
           - Register for a free account at [Neon.tech](https://neon.tech/) or [Supabase.com](https://supabase.com/).
           - Create a new database project and copy the **Connection String** (PostgreSQL URI).
             *Format example:* `postgresql://user:password@host/dbname?sslmode=require`
        
        2. **Configure Streamlit secrets (for Streamlit Community Cloud):**
           - Open your Streamlit App dashboard.
           - Go to **App Settings** -> **Secrets**.
           - Paste your database URL as `DATABASE_URL`:
             ```toml
             DATABASE_URL = "postgresql://user:password@host/dbname?sslmode=require"
             ```
           - Click **Save**. Streamlit will automatically restart the app with the new persistence settings.
        
        3. **Configure Locally (for Development):**
           - Create a file named `.env` in the root folder of the project.
           - Add:
             ```text
             DATABASE_URL=postgresql://user:password@host/dbname?sslmode=require
             ```
        
        ---
        """
    )
    
    st.subheader("Current Configuration Status")
    if DATABASE_URL is None or DATABASE_URL.startswith("sqlite"):
        st.warning("⚠️ **Vulnerable:** Currently running on local temporary SQLite. Data will reset on container inactivity.")
    else:
        st.success("✅ **Secure:** Connected to a remote persistent database.")
        # Print sanitised database host details
        host_info = DATABASE_URL.split("@")[-1] if "@" in DATABASE_URL else DATABASE_URL
        st.code(f"Host Details: {host_info}", language="text")

# -------------------------------------------------------------
# TAB 4: Maintenance & Reset
# -------------------------------------------------------------
with tab_maintenance:
    col_left, col_right = st.columns(2)
    
    # ---- Left Column: Selective Purge ----
    with col_left:
        st.subheader("⚡ Selective Purge")
        st.write("Choose specific data categories to delete. Other records will remain intact.")
        
        clear_holdings = st.checkbox("💼 Portfolio Holdings & Snapshots", value=False, help="Delete all transaction records, holdings history, and trend snapshots.")
        clear_universe = st.checkbox("📈 Stock Screener Universe Master", value=False, help="Delete all stock master files uploaded to the screener universe.")
        clear_price_cache = st.checkbox("❄️ Price History Cache", value=False, help="Delete historical price series data cached for charts and quant models.")
        clear_watchlist = st.checkbox("⭐ Watchlist & Alerts", value=False, help="Delete active watchlist items and price threshold notifications.")
        clear_metadata = st.checkbox("ℹ️ System Metadata", value=False, help="Delete upload timestamps and general app parameters.")
        clear_mf_holdings = st.checkbox("📊 Mutual Fund Holdings Data", value=False, help="Delete all uploaded mutual fund sector holding records.")
        
        st.write("")
        
        confirm_text_selective = st.text_input(
            "To authorize selective deletion, type **PURGE** below:",
            placeholder="Type here...",
            key="confirm_selective"
        )
        
        any_checked = clear_holdings or clear_universe or clear_price_cache or clear_watchlist or clear_metadata or clear_mf_holdings
        btn_disabled_selective = (confirm_text_selective != "PURGE") or not any_checked
        
        if st.button("🗑️ Purge Selected Categories", type="primary", width='stretch', disabled=btn_disabled_selective):
            db = SessionLocal()
            deleted_log = []
            try:
                if clear_holdings:
                    h_cnt = db.query(Holding).delete()
                    ts_cnt = db.query(TrendSnapshot).delete()
                    ps_cnt = db.query(PortfolioSnapshot).delete()
                    deleted_log.append(f"Holdings ({h_cnt}), Trend Snapshots ({ts_cnt}), Portfolio Snapshots ({ps_cnt})")
                    
                if clear_universe:
                    u_cnt = db.query(StockMaster).delete()
                    deleted_log.append(f"Stock Universe Master ({u_cnt})")
                    
                if clear_price_cache:
                    p_cnt = db.query(PriceHistory).delete()
                    deleted_log.append(f"Price History Cache ({p_cnt})")
                    
                if clear_watchlist:
                    w_cnt = db.query(Watchlist).delete()
                    a_cnt = db.query(Alert).delete()
                    deleted_log.append(f"Watchlist ({w_cnt}), Alerts ({a_cnt})")
                    
                if clear_metadata:
                    m_cnt = db.query(Metadata).delete()
                    deleted_log.append(f"System Metadata ({m_cnt})")

                if clear_mf_holdings:
                    mf_cnt = db.query(MFHolding).delete()
                    if "mf_holdings" in st.session_state:
                        st.session_state["mf_holdings"] = {}
                    deleted_log.append(f"MF Holdings ({mf_cnt})")
                    
                db.commit()
                st.success("✅ Selected categories purged successfully:\n" + "\n".join([f"- {item}" for item in deleted_log]))
                st.rerun()
            except Exception as e:
                db.rollback()
                st.error(f"Error executing selective purge: {e}")
            finally:
                db.close()
                
    # ---- Right Column: Full Database Wipe & File Cleanup ----
    with col_right:
        st.markdown(
            """
            <div style="border: 2px solid #ef4444; border-radius: 8px; padding: 20px; background-color: rgba(239, 68, 68, 0.05);">
                <h3 style="color: #ef4444; margin-top: 0;">⚠️ Danger Zone: Full Wipe</h3>
                <p style="color: #cbd5e1; font-size: 0.9rem;">
                    Performing a full database purge will completely wipe the database clean. All portfolios, watchlists,
                    recommendations, cached stock histories, and system settings will be irreversibly deleted.
                </p>
            </div>
            """,
            unsafe_allow_html=True
        )
        
        st.write("")
        
        confirm_text_full = st.text_input(
            "To authorize complete database wipe, type **PURGE ALL** below:",
            placeholder="Type here...",
            key="confirm_full"
        )
        
        btn_disabled_full = (confirm_text_full != "PURGE ALL")
        
        if st.button("🔥 Full Database Reset (Delete All)", type="primary", width='stretch', disabled=btn_disabled_full):
            db = SessionLocal()
            try:
                tables = [
                    (Holding, "Holdings"),
                    (PriceHistory, "Price History"),
                    (TrendSnapshot, "Trend Snapshots"),
                    (PortfolioSnapshot, "Portfolio Snapshots"),
                    (Watchlist, "Watchlist"),
                    (Alert, "Alerts"),
                    (StockMaster, "Stock Master"),
                    (Metadata, "Metadata"),
                    (MFHolding, "MF Holdings"),
                ]
                
                summary_msgs = []
                for model, name in tables:
                    count = db.query(model).delete()
                    summary_msgs.append(f"- Deleted {count} {name} records")
                    
                # Reset MF session state
                if "mf_holdings" in st.session_state:
                    st.session_state["mf_holdings"] = {}
                    
                db.commit()
                st.success("🎉 Full database reset completed successfully:\n" + "\n".join(summary_msgs))
                st.rerun()
            except Exception as e:
                db.rollback()
                st.error(f"Error resetting database: {e}")
            finally:
                db.close()
                
        st.divider()
        st.subheader("🧹 Clean Up Temporary Files")
        
        project_root = Path(__file__).parent.parent
        data_extensions = ['.csv', '.xlsx', '.xls']
        data_keywords = ['holding', 'stock', 'portfolio', 'price', 'shares', 'position']
        
        found_files = []
        search_dirs = [project_root, project_root / 'data', project_root / 'uploads', project_root / 'files']
        
        for search_dir in search_dirs:
            if search_dir.exists():
                for file_path in search_dir.rglob('*'):
                    if file_path.is_file() and file_path.suffix in data_extensions:
                        filename_lower = file_path.name.lower()
                        if any(keyword in filename_lower for keyword in data_keywords):
                            found_files.append(file_path)
                            
        if found_files:
            st.warning(f"Found {len(found_files)} data file(s):")
            file_list = []
            for file_path in found_files:
                size_kb = file_path.stat().st_size / 1024
                st.markdown(f"- **{file_path.name}** ({size_kb:.2f} KB)")
                file_list.append(file_path)
                
            st.write("")
            confirm_files_wipe = st.text_input(
                "To authorize deletion of temporary files, type **DELETE FILES** below:",
                placeholder="Type here...",
                key="confirm_files"
            )
            
            if st.button("🗑️ Delete All Data Files", key="delete_files", width='stretch', disabled=(confirm_files_wipe != "DELETE FILES")):
                deleted = 0
                for file_path in file_list:
                    try:
                        file_path.unlink()
                        deleted += 1
                    except Exception as e:
                        st.error(f"Failed to delete {file_path.name}: {e}")
                st.success(f"✅ Deleted {deleted} file(s)!")
                st.rerun()
        else:
            st.success("✅ No temporary files found in project directories.")