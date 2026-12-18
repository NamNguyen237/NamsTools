import concurrent.futures
import html
import os
import shlex
import sys
import threading
import time

from PyQt6.QtCore import QSettings, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPalette
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import scramble_gdrive as sg


DARK_STYLE = """
QMainWindow {
    background-color: #0f1218;
}
QWidget {
    color: #e2e8f0;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}
QLabel {
    background-color: transparent;
    border: none;
}
QFrame#panel {
    background-color: #171c25;
    border: 1px solid #263042;
    border-radius: 10px;
}
QFrame#modeCard {
    background-color: #131820;
    border: 1.5px solid #293548;
    border-radius: 9px;
}
QFrame#modeCard:hover {
    border-color: #475569;
    background-color: #19202c;
}
QFrame#modeCard[selected="true"] {
    background-color: #17253a;
    border: 1.5px solid #38bdf8;
}
QTabWidget::pane {
    background-color: #171c25;
    border: 1px solid #263042;
    border-radius: 10px;
    border-top-left-radius: 0px;
    padding: 4px;
}
QTabBar::tab {
    background-color: #131820;
    color: #94a3b8;
    border: 1px solid #263042;
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 7px 18px;
    margin-right: 4px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background-color: #171c25;
    color: #38bdf8;
    border-color: #263042;
}
QTabBar::tab:hover:!selected {
    color: #e2e8f0;
}
QLineEdit, QComboBox {
    background-color: #0d1117;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 3px 8px;
    color: #f8fafc;
    min-height: 24px;
    max-height: 32px;
}
QSpinBox {
    min-height: 28px;
    max-height: 32px;
}
QLineEdit:focus, QComboBox:focus {
    border-color: #38bdf8;
}
QLineEdit:disabled, QComboBox:disabled {
    background-color: #12161f;
    color: #64748b;
    border-color: #212836;
}
QLabel:disabled {
    color: #64748b;
}
QPushButton {
    background-color: #232d3f;
    border: 1px solid #36455e;
    border-radius: 7px;
    padding: 5px 14px;
    color: #f1f5f9;
    font-weight: 600;
    min-height: 24px;
}
QPushButton:hover {
    background-color: #2e3b52;
}
QPushButton:disabled {
    background-color: #181d26;
    color: #64748b;
    border-color: #252d3b;
}
QPushButton#segBtn {
    background-color: #131820;
    border: 1px solid #2c384d;
    border-radius: 7px;
    padding: 6px 16px;
    color: #94a3b8;
    font-weight: 600;
}
QPushButton#segBtn:checked {
    background-color: #1e3a5f;
    border-color: #38bdf8;
    color: #f0f9ff;
}
QPushButton#segBtnRestore:checked {
    background-color: #5c3409;
    border-color: #f59e0b;
    color: #fef3c7;
}
QPushButton#btnStart {
    background-color: #15803d;
    border-color: #22c55e;
    color: #ffffff;
    font-size: 13.5px;
    padding: 8px 20px;
}
QPushButton#btnStart:hover {
    background-color: #16a34a;
}
QPushButton#btnStart[restore="true"] {
    background-color: #b45309;
    border-color: #f59e0b;
}
QPushButton#btnStart[restore="true"]:hover {
    background-color: #d97706;
}
QPushButton#btnStart:disabled {
    background-color: #1e2530;
    border-color: #2d3748;
    color: #64748b;
}
QPushButton#btnDryRun {
    background-color: #1d4ed8;
    border-color: #3b82f6;
    color: #ffffff;
    padding: 8px 16px;
}
QPushButton#btnDryRun:hover {
    background-color: #2563eb;
}
QPushButton#btnDryRun:disabled {
    background-color: #1e2530;
    border-color: #2d3748;
    color: #64748b;
}
QPushButton#btnStop {
    background-color: #991b1b;
    border-color: #ef4444;
    color: #ffffff;
    padding: 8px 16px;
}
QPushButton#btnStop:hover {
    background-color: #dc2626;
}
QPushButton#btnStop:disabled {
    background-color: #1e2530;
    border-color: #2d3748;
    color: #64748b;
}
QPushButton#btnGhost {
    background-color: transparent;
    border: 1px solid #2b3547;
    color: #94a3b8;
    padding: 4px 10px;
    font-size: 12px;
}
QPushButton#btnGhost:hover {
    color: #f1f5f9;
    border-color: #475569;
}
QProgressBar {
    background-color: #0d1117;
    border: 1px solid #263042;
    border-radius: 6px;
    text-align: center;
    height: 18px;
    color: #f8fafc;
    font-weight: 600;
    font-size: 11.5px;
}
QProgressBar::chunk {
    background-color: #22c55e;
    border-radius: 5px;
}
QPlainTextEdit#logView {
    background-color: #0b0e14;
    border: 1px solid #263042;
    border-radius: 8px;
    font-family: Consolas, "Cascadia Mono", monospace;
    font-size: 12px;
    padding: 6px;
}
QLabel#cardTitle {
    font-weight: 700;
    font-size: 13px;
    color: #f1f5f9;
}
QLabel#cardDesc {
    color: #94a3b8;
    font-size: 11.5px;
}
QLabel#hintBanner {
    background-color: #101827;
    border: 1px solid #1e334f;
    border-radius: 7px;
    padding: 7px 10px;
    color: #93c5fd;
    font-size: 12px;
}
QLabel#sectionLbl {
    color: #7dd3fc;
    font-weight: 700;
    font-size: 12px;
    padding-top: 4px;
}
QLabel#muted {
    color: #94a3b8;
    font-size: 11.5px;
}
QLabel#badgeGreen {
    background-color: #0f291e;
    border: 1px solid #166534;
    border-radius: 10px;
    padding: 2px 10px;
    color: #4ade80;
    font-weight: 600;
    font-size: 12px;
}
QLabel#badgeWarn {
    background-color: #2e1f0d;
    border: 1px solid #92400e;
    border-radius: 10px;
    padding: 2px 10px;
    color: #fbbf24;
    font-weight: 600;
    font-size: 12px;
}
QLabel#badgeErr {
    background-color: #2c1215;
    border: 1px solid #991b1b;
    border-radius: 10px;
    padding: 2px 10px;
    color: #f87171;
    font-weight: 600;
    font-size: 12px;
}
"""


class ModeCard(QFrame):
    clicked = pyqtSignal(str)

    def __init__(self, mode_id: str, title: str, desc: str, tooltip: str, parent=None):
        super().__init__(parent)
        self.mode_id = mode_id
        self.setObjectName("modeCard")
        self.setProperty("selected", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(3)

        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("cardTitle")

        self.desc_lbl = QLabel(desc)
        self.desc_lbl.setObjectName("cardDesc")
        self.desc_lbl.setWordWrap(True)

        layout.addWidget(self.title_lbl)
        layout.addWidget(self.desc_lbl)

    def mousePressEvent(self, event):
        if self.isEnabled():
            self.clicked.emit(self.mode_id)
        super().mousePressEvent(event)

    def set_selected(self, selected: bool):
        self.setProperty("selected", selected)
        self.title_lbl.setStyleSheet("color: #38bdf8;" if selected else "color: #f1f5f9;")
        self.style().unpolish(self)
        self.style().polish(self)


class JobWorker(QThread):
    log_signal = pyqtSignal(str)
    progress_signal = pyqtSignal(int, int, int, int, int)  # done, total, processed, skipped, failed
    finished_signal = pyqtSignal(dict)

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.stop_event = threading.Event()

    def request_stop(self):
        self.stop_event.set()
        sg._terminate_active_procs()

    def run(self):
        cfg = self.cfg
        sg.set_hide_console(True)
        sg.set_log_callback(self.log_signal.emit)

        processed = 0
        skipped = 0
        failed: list[tuple[str, str]] = []
        notices: list[str] = []
        notices_lock = threading.Lock()
        t0 = time.perf_counter()

        try:
            mode = cfg["mode"]  # "fmp4", "aes128", "v6"
            lossless_copy = mode in ("fmp4", "aes128")
            lossless_aes128 = (mode == "aes128")
            restore = cfg["restore"]
            dry_run = cfg["dry_run"]
            overwrite = cfg["overwrite"]
            batch_mode = cfg["batch_mode"]
            target_path = cfg["target_path"]

            if cfg["test_seconds"] > 0 and overwrite and not dry_run:
                raise ValueError(
                    "CẢNH BÁO AN TOÀN: Không được bật 'Ghi đè file gốc' khi 'Xuất thử N giây' > 0!"
                )

            if batch_mode:
                if not os.path.isdir(target_path):
                    raise FileNotFoundError(f"Thư mục không tồn tại: {target_path}")
                videos = sg.find_videos_same_dir(target_path)
                base_dir = os.path.abspath(target_path)
            else:
                if not os.path.isfile(target_path):
                    raise FileNotFoundError(f"File video không tồn tại: {target_path}")
                videos = [os.path.abspath(target_path)]
                base_dir = os.path.dirname(os.path.abspath(target_path))

            total = len(videos)
            mode_name = sg._describe_mode(restore, lossless_copy, lossless_aes128)
            workers = max(1, int(cfg["workers"])) if (batch_mode and not dry_run) else 1

            if overwrite:
                out_subdir = None
            elif restore:
                out_subdir = os.path.join(base_dir, "restored_out")
            elif lossless_copy:
                out_subdir = os.path.join(base_dir, "lossless_aes128_out" if lossless_aes128 else "lossless_fmp4_out")
            else:
                out_subdir = os.path.join(base_dir, "scrambled_out")

            self.log_signal.emit("=" * 72)
            self.log_signal.emit(f"Chế độ       : {mode_name}{' [XEM TRƯỚC / DRY-RUN]' if dry_run else ''}")
            self.log_signal.emit(f"Nguồn        : {target_path} ({total} file video)")
            self.log_signal.emit(f"Ghi đè gốc   : {'CÓ' if overwrite else f'KHÔNG (xuất vào {out_subdir})'}")
            self.log_signal.emit(
                f"Thiết bị     : {cfg['gpu_label']} | Workers: {workers} | HLS_TIME: {cfg['hls_time']}s | Force: {cfg['force']}"
            )
            self.log_signal.emit("=" * 72)

            if total == 0:
                self.log_signal.emit("Không tìm thấy file video nào cùng cấp thư mục.")
                self.progress_signal.emit(0, 0, 0, 0, 0)
                return

            self.progress_signal.emit(0, total, 0, 0, 0)

            if dry_run:
                for idx, vp in enumerate(videos, start=1):
                    if self.stop_event.is_set():
                        break
                    name = os.path.basename(vp)
                    try:
                        will_skip, desc = sg._dry_run_inspect(
                            vp, restore, lossless_copy, lossless_aes128, cfg["force"]
                        )
                        self.log_signal.emit(f"[{idx}/{total}] {name}  ->  [{desc}]")
                        if will_skip:
                            skipped += 1
                        else:
                            processed += 1
                    except Exception as exc:
                        self.log_signal.emit(f"[{idx}/{total}] [LỖI ĐỌC FILE] {name}: {exc}")
                        failed.append((name, str(exc)))
                    self.progress_signal.emit(idx, total, processed, skipped, len(failed))
            else:
                stem_locks: dict[str, threading.Lock] = {}
                stem_locks_guard = threading.Lock()

                def get_stem_lock(path_in: str) -> threading.Lock:
                    key = os.path.normcase(os.path.splitext(os.path.basename(path_in))[0])
                    with stem_locks_guard:
                        lk = stem_locks.get(key)
                        if lk is None:
                            lk = threading.Lock()
                            stem_locks[key] = lk
                        return lk

                def run_one(idx: int, video_path: str) -> tuple[str, str, str | None]:
                    name = os.path.basename(video_path)
                    prefix = f"[{idx}/{total}] "
                    if self.stop_event.is_set():
                        return name, "cancelled", None

                    out_path = None
                    if not overwrite:
                        stem = os.path.splitext(name)[0]
                        ext_out = ".ts" if (lossless_copy and lossless_aes128 and not restore) else ".mp4"
                        out_path = os.path.join(out_subdir, f"{stem}{ext_out}")

                    local_notices: list[str] = []
                    with get_stem_lock(video_path):
                        if self.stop_event.is_set():
                            return name, "cancelled", None
                        self.log_signal.emit(f"{prefix}[BẮT ĐẦU] {name}")
                        try:
                            res = sg.process_video(
                                input_path=video_path,
                                output_path=out_path,
                                passphrase=cfg["passphrase"],
                                restore=restore,
                                lossless_copy=lossless_copy,
                                lossless_aes128=lossless_aes128,
                                create_m3u8=cfg["create_m3u8"],
                                hls_time=cfg["hls_time"],
                                url_encode_m3u8_uri=cfg["url_encode_m3u8_uri"],
                                aes_key_filename=cfg["aes_key_filename"],
                                aes_key_uri=cfg["aes_key_uri"],
                                overwrite=overwrite,
                                use_nvenc=cfg["use_nvenc"],
                                gpu_index=cfg["gpu_index"],
                                auto_reencode_broken=cfg["auto_reencode_broken"],
                                reencode_h264_10bit=cfg["reencode_h264_10bit"],
                                max_segment_reencode_sec=cfg["max_segment_reencode_sec"],
                                test_seconds=cfg["test_seconds"],
                                force=cfg["force"],
                                notices_out=local_notices,
                                stop_event=self.stop_event,
                                show_stats=False,
                                log_prefix=prefix,
                            )
                            if local_notices:
                                with notices_lock:
                                    notices.extend(local_notices)
                            return name, res, None
                        except InterruptedError:
                            return name, "cancelled", None
                        except Exception as exc:
                            err_detail = str(exc)
                            if isinstance(exc, sg.subprocess.CalledProcessError) and getattr(exc, "stderr", None):
                                err_detail = f"{exc} ({exc.stderr})"
                            self.log_signal.emit(f"{prefix}[LỖI] {name}: {err_detail}")
                            return name, "failed", err_detail

                done_count = 0
                executor = concurrent.futures.ThreadPoolExecutor(max_workers=workers)
                pending: set[concurrent.futures.Future] = set()
                try:
                    for idx, vp in enumerate(videos, start=1):
                        pending.add(executor.submit(run_one, idx, vp))

                    while pending:
                        if self.stop_event.is_set():
                            for fut in pending:
                                fut.cancel()
                            sg._terminate_active_procs()
                        done_set, pending = concurrent.futures.wait(
                            pending, timeout=0.2, return_when=concurrent.futures.FIRST_COMPLETED
                        )
                        for fut in done_set:
                            if fut.cancelled():
                                continue
                            fname, status, err = fut.result()
                            if status == "processed":
                                processed += 1
                                done_count += 1
                            elif status == "skipped":
                                skipped += 1
                                done_count += 1
                            elif status == "failed":
                                failed.append((fname, err or "unknown"))
                                done_count += 1
                            self.progress_signal.emit(done_count, total, processed, skipped, len(failed))
                finally:
                    executor.shutdown(wait=True, cancel_futures=True)

            elapsed = time.perf_counter() - t0
            self.log_signal.emit("=" * 72)
            if self.stop_event.is_set():
                self.log_signal.emit(
                    f"[ĐÃ DỪNG AN TOÀN - {elapsed:.1f}s] Đã dọn sạch file tạm; file gốc chưa xong vẫn nguyên vẹn."
                )
            self.log_signal.emit(
                f"TỔNG KẾT ({elapsed:.1f}s): Thành công={processed} | Bỏ qua={skipped} | Lỗi={len(failed)}"
            )
            if lossless_copy and lossless_aes128 and not restore and processed > 0 and not dry_run:
                key_dir = base_dir if overwrite else out_subdir
                self.log_signal.emit(
                    f"[LƯU Ý BẢO MẬT] File khóa 16-byte: {os.path.join(key_dir, cfg['aes_key_filename'])} "
                    "(không nên upload công khai chung với video lên Drive)."
                )
            if notices:
                self.log_signal.emit("Lưu ý / file xử lý đặc biệt:")
                for n in notices:
                    self.log_signal.emit(f"  - {n}")
            if failed:
                self.log_signal.emit("Danh sách file lỗi:")
                for fn, er in failed:
                    self.log_signal.emit(f"  - {fn}: {er}")
            self.log_signal.emit("=" * 72)
        except Exception as exc:
            self.log_signal.emit(f"[LỖI] {exc}")
            failed.append(("(system)", str(exc)))
        finally:
            sg.set_log_callback(None)
            sg.set_hide_console(False)
            self.finished_signal.emit({
                "processed": processed,
                "skipped": skipped,
                "failed": len(failed),
                "cancelled": self.stop_event.is_set(),
                "elapsed": time.perf_counter() - t0,
            })


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Video WebDAV / Drive Tool")
        self.resize(940, 780)
        self.setMinimumSize(880, 680)
        self.settings = QSettings("AntigravityTools", "ScrambleGDriveGUI")
        self.script_dir = os.path.dirname(os.path.abspath(__file__))
        self.worker: JobWorker | None = None
        self.current_mode = "fmp4"
        self.gpus: list[dict] = []

        self._build_ui()
        self._load_gpus()
        self._load_settings()
        self._sync_ui_state()
        self._refresh_target_count()

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # ===== 1. KHUNG CHỌN CHẾ ĐỘ + HÀNH ĐỘNG =====
        top_panel = QFrame()
        top_panel.setObjectName("panel")
        top_v = QVBoxLayout(top_panel)
        top_v.setContentsMargins(14, 12, 14, 12)
        top_v.setSpacing(10)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)

        self.card_fmp4 = ModeCard(
            "fmp4",
            "fMP4 + .m3u8 (rclone crypt)",
            "Lossless -c copy · Không mã hóa\n0% mất chất lượng · Tua mượt WebDAV",
            "Remux thuần sang fMP4 single-file + byte-range .m3u8 (không nén lại video), tối ưu để upload qua rclone crypt / Alist Crypt.",
        )
        self.card_aes = ModeCard(
            "aes128",
            "HLS AES-128 (.ts + .m3u8)",
            "Lossless -c copy · Tự mã hóa mật khẩu\nKhông cần rclone crypt · 0% mất chất lượng",
            "Mã hóa AES-128 từng đoạn byte-range bằng -c copy; giải mã offline về MP4 gốc bằng Passphrase.",
        )
        self.card_v6 = ModeCard(
            "v6",
            "Scramble hình ảnh v6 (20×15)",
            "Re-encode GPU/CPU · Xáo trộn khung hình\nXem trực tiếp trên web Google Drive",
            "Xáo trộn lưới 20×15 + lật ô + đảo màu, tương thích Tampermonkey WebGL trên drive.google.com.",
        )

        self.mode_cards = {
            "fmp4": self.card_fmp4,
            "aes128": self.card_aes,
            "v6": self.card_v6,
        }
        for card in self.mode_cards.values():
            card.clicked.connect(self._on_mode_selected)
            cards_row.addWidget(card, 1)
        top_v.addLayout(cards_row)

        # Hàng nút chọn hành động (Segmented toggle)
        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        act_lbl = QLabel("Hành động:")
        act_lbl.setStyleSheet("font-weight: 600; color: #94a3b8;")

        self.btn_act_encode = QPushButton("Đóng gói / Mã hóa")
        self.btn_act_encode.setObjectName("segBtn")
        self.btn_act_encode.setCheckable(True)
        self.btn_act_encode.setChecked(True)

        self.btn_act_restore = QPushButton("Khôi phục về MP4 gốc")
        self.btn_act_restore.setObjectName("segBtnRestore")
        self.btn_act_restore.setCheckable(True)

        self.act_group = QButtonGroup(self)
        self.act_group.setExclusive(True)
        self.act_group.addButton(self.btn_act_encode)
        self.act_group.addButton(self.btn_act_restore)
        self.btn_act_encode.toggled.connect(self._sync_ui_state)

        act_row.addWidget(act_lbl)
        act_row.addWidget(self.btn_act_encode)
        act_row.addWidget(self.btn_act_restore)
        act_row.addStretch(1)
        top_v.addLayout(act_row)
        root.addWidget(top_panel)

        # ===== 2. TAB CÀI ĐẶT (CƠ BẢN / NÂNG CAO) =====
        self.tabs = QTabWidget()
        self.tabs.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        # --- TAB 1: CÀI ĐẶT CHÍNH ---
        tab_basic = QWidget()
        basic_v = QVBoxLayout(tab_basic)
        basic_v.setContentsMargins(14, 12, 14, 12)
        basic_v.setSpacing(10)

        # Dòng 1: Phạm vi & đếm số file
        scope_row = QHBoxLayout()
        scope_row.setSpacing(14)
        self.rb_batch = QRadioButton("Cả thư mục cùng cấp")
        self.rb_single = QRadioButton("1 file video lẻ")
        self.rb_batch.setChecked(True)
        self.scope_group = QButtonGroup(self)
        self.scope_group.addButton(self.rb_batch)
        self.scope_group.addButton(self.rb_single)
        self.rb_batch.toggled.connect(self._on_scope_changed)

        self.lbl_file_count = QLabel("")
        self.lbl_file_count.setObjectName("badgeGreen")

        scope_row.addWidget(self.rb_batch)
        scope_row.addWidget(self.rb_single)
        scope_row.addStretch(1)
        scope_row.addWidget(self.lbl_file_count)
        basic_v.addLayout(scope_row)

        # Dòng 2: Đường dẫn thư mục/file
        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        self.ed_path = QLineEdit(self.script_dir)
        self.ed_path.textChanged.connect(self._refresh_target_count)
        self.btn_browse = QPushButton("Chọn...")
        self.btn_browse.clicked.connect(self._browse_target)
        path_row.addWidget(self.ed_path, 1)
        path_row.addWidget(self.btn_browse)
        basic_v.addLayout(path_row)

        # Dòng 3: Mật khẩu (TỰ ẨN HOÀN TOÀN ở chế độ fMP4 thuần!)
        self.pass_container = QWidget()
        pass_row = QHBoxLayout(self.pass_container)
        pass_row.setContentsMargins(0, 0, 0, 0)
        pass_row.setSpacing(8)
        lbl_pw = QLabel("Passphrase:")
        self.ed_pass = QLineEdit(sg.PASSPHRASE)
        self.ed_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_pass.setPlaceholderText("Nhập mật khẩu mã hóa / giải mã...")
        self.btn_eye = QPushButton("Hiện")
        self.btn_eye.setCheckable(True)
        self.btn_eye.toggled.connect(self._on_toggle_pass_vis)
        self.chk_remember_pass = QCheckBox("Nhớ mật khẩu")
        pass_row.addWidget(lbl_pw)
        pass_row.addWidget(self.ed_pass, 1)
        pass_row.addWidget(self.btn_eye)
        pass_row.addWidget(self.chk_remember_pass)
        basic_v.addWidget(self.pass_container)

        # Dòng 4: Thông số lõi (HLS_TIME + Thiết bị GPU + Số luồng)
        hw_row = QHBoxLayout()
        hw_row.setSpacing(10)

        self.hls_widget = QWidget()
        hls_h = QHBoxLayout(self.hls_widget)
        hls_h.setContentsMargins(0, 0, 0, 0)
        hls_h.setSpacing(6)
        hls_h.addWidget(QLabel("HLS_TIME:"))
        self.sp_hls_time = QSpinBox()
        self.sp_hls_time.setRange(1, 60)
        self.sp_hls_time.setValue(sg.HLS_TIME)
        self.sp_hls_time.setSuffix(" s")
        self.sp_hls_time.setMinimumWidth(78)
        self.sp_hls_time.setToolTip("Độ dài mục tiêu mỗi đoạn byte-range trong .m3u8 (mặc định 4s).")
        self.sp_hls_time.valueChanged.connect(self._sync_ui_state)
        hls_h.addWidget(self.sp_hls_time)

        lbl_dev = QLabel("Thiết bị:")
        self.cb_gpu = QComboBox()
        self.cb_gpu.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.cb_gpu.currentIndexChanged.connect(self._sync_ui_state)
        self.btn_refresh_gpu = QPushButton("Quét GPU")
        self.btn_refresh_gpu.setToolTip("Quét lại danh sách GPU qua nvidia-smi")
        self.btn_refresh_gpu.clicked.connect(self._load_gpus)

        lbl_wk = QLabel("Luồng:")
        self.sp_workers = QSpinBox()
        self.sp_workers.setRange(1, 8)
        self.sp_workers.setValue(1)
        self.sp_workers.setMinimumWidth(68)
        self.sp_workers.setToolTip("Số video chạy song song (gợi ý 2–3 cho Tesla V100 hoặc chế độ Lossless -c copy).")

        hw_row.addWidget(self.hls_widget)
        hw_row.addWidget(lbl_dev)
        hw_row.addWidget(self.cb_gpu, 1)
        hw_row.addWidget(self.btn_refresh_gpu)
        hw_row.addWidget(lbl_wk)
        hw_row.addWidget(self.sp_workers)
        basic_v.addLayout(hw_row)

        # Dòng 5: 3 checkbox gọn gàng (tự ẩn những ô không liên quan!)
        opt_row = QHBoxLayout()
        opt_row.setSpacing(20)

        self.chk_overwrite = QCheckBox("Ghi đè trực tiếp file gốc")
        self.chk_overwrite.setChecked(True)
        self.chk_overwrite.setToolTip(
            "Bật = thay thế file gốc sau khi xử lý xong từng file (không tốn gấp đôi ổ cứng).\n"
            "Tắt = xuất sang thư mục con (lossless_fmp4_out / scrambled_out / restored_out)."
        )
        self.chk_overwrite.toggled.connect(self._sync_ui_state)

        self.chk_auto_fix = QCheckBox("Tự sửa file dị (VP9 / 1 keyframe)")
        self.chk_auto_fix.setChecked(True)
        self.chk_auto_fix.setToolTip(
            "Keyframe thưa vẫn tự co giãn bằng -c copy (0% mất chất lượng).\n"
            "Chỉ tự nén lại riêng file có codec không copy được (VP9/AVI), lỗi timestamp, hoặc phim ≥30s mà chỉ có 1 keyframe duy nhất."
        )
        self.chk_auto_fix.toggled.connect(self._sync_ui_state)

        self.chk_v6_m3u8 = QCheckBox("Tạo kèm fMP4 + .m3u8")
        self.chk_v6_m3u8.setChecked(True)
        self.chk_v6_m3u8.setToolTip("Xuất fMP4 single-file kèm playlist byte-range .m3u8 (tối ưu WebDAV).")
        self.chk_v6_m3u8.toggled.connect(self._sync_ui_state)

        opt_row.addWidget(self.chk_overwrite)
        opt_row.addWidget(self.chk_auto_fix)
        opt_row.addWidget(self.chk_v6_m3u8)
        opt_row.addStretch(1)
        basic_v.addLayout(opt_row)

        # Dòng 6: Thanh tóm tắt 1 dòng sạch sẽ
        self.lbl_banner = QLabel("")
        self.lbl_banner.setObjectName("hintBanner")
        self.lbl_banner.setWordWrap(True)
        self.lbl_banner.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        basic_v.addWidget(self.lbl_banner)
        basic_v.addStretch(1)

        self.tabs.addTab(tab_basic, "Cài đặt chính")

        # --- TAB 2: TÙY CHỌN NÂNG CAO ---
        tab_adv = QWidget()
        adv_form = QFormLayout(tab_adv)
        adv_form.setContentsMargins(16, 12, 16, 12)
        adv_form.setHorizontalSpacing(14)
        adv_form.setVerticalSpacing(9)
        adv_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        adv_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.chk_url_encode = QCheckBox("Percent-encode tên file trong .m3u8 (chuẩn WebDAV/HTTP)")
        self.chk_url_encode.setChecked(True)
        self.chk_url_encode.setToolTip("Bật để tên file chứa dấu cách, [], (), tiếng Nhật/Trung, emoji chạy chuẩn qua WebDAV.")
        adv_form.addRow("Đường dẫn .m3u8:", self.chk_url_encode)

        self.ed_aes_file = QLineEdit(sg.AES_KEY_FILENAME)
        self.ed_aes_file.setToolTip("Tên file khóa 16-byte được tạo khi dùng chế độ HLS AES-128.")
        adv_form.addRow("Tên file khóa AES:", self.ed_aes_file)

        self.ed_aes_uri = QLineEdit(sg.AES_KEY_URI)
        self.ed_aes_uri.setPlaceholderText("Để trống = dùng tên file khóa; hoặc nhập URL riêng (vd http://127.0.0.1:8765/hls_aes128.key)")
        adv_form.addRow("AES Key URI:", self.ed_aes_uri)

        self.chk_fix_10bit = QCheckBox("Chuyển H.264 10-bit về 8-bit (bật nếu xem trên trình duyệt web hls.js)")
        self.chk_fix_10bit.setChecked(False)
        adv_form.addRow("H.264 10-bit:", self.chk_fix_10bit)

        seg_row = QHBoxLayout()
        seg_row.setSpacing(8)
        self.sp_max_seg = QSpinBox()
        self.sp_max_seg.setRange(0, 300)
        self.sp_max_seg.setValue(0)
        self.sp_max_seg.setSuffix(" s")
        self.sp_max_seg.setFixedWidth(84)
        lbl_seg_hint = QLabel("0 = tự co giãn keyframe thoải mái (chỉ sửa ca 1 keyframe duy nhất)")
        lbl_seg_hint.setObjectName("muted")
        seg_row.addWidget(self.sp_max_seg)
        seg_row.addWidget(lbl_seg_hint, 1)
        adv_form.addRow("Ngưỡng re-encode:", seg_row)

        test_row = QHBoxLayout()
        test_row.setSpacing(8)
        self.sp_test_sec = QSpinBox()
        self.sp_test_sec.setRange(0, 600)
        self.sp_test_sec.setValue(0)
        self.sp_test_sec.setSuffix(" s")
        self.sp_test_sec.setFixedWidth(84)
        self.sp_test_sec.valueChanged.connect(self._sync_ui_state)
        self.lbl_test_hint = QLabel("0 = chạy cả phim (tự khóa khi đang bật 'Ghi đè file gốc')")
        self.lbl_test_hint.setObjectName("muted")
        test_row.addWidget(self.sp_test_sec)
        test_row.addWidget(self.lbl_test_hint, 1)
        adv_form.addRow("Xuất thử đầu phim:", test_row)

        self.chk_force = QCheckBox("Ép chạy lại bỏ qua tag trạng thái (Force — dùng khi restore file cũ chưa có tag)")
        self.chk_force.setChecked(False)
        adv_form.addRow("Trạng thái file:", self.chk_force)

        self.tabs.addTab(tab_adv, "Tùy chọn nâng cao")
        root.addWidget(self.tabs)

        # ===== 3. HÀNG NÚT THỰC THI =====
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.btn_dry = QPushButton("Xem trước (Dry-run)")
        self.btn_dry.setObjectName("btnDryRun")
        self.btn_dry.clicked.connect(lambda: self._start_job(dry_run=True))

        self.btn_start = QPushButton("Bắt đầu")
        self.btn_start.setObjectName("btnStart")
        self.btn_start.clicked.connect(lambda: self._start_job(dry_run=False))

        self.btn_stop = QPushButton("Dừng an toàn")
        self.btn_stop.setObjectName("btnStop")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._stop_job)

        self.btn_copy_cli = QPushButton("Copy lệnh CLI")
        self.btn_copy_cli.clicked.connect(self._copy_cli_command)

        btn_row.addWidget(self.btn_dry)
        btn_row.addWidget(self.btn_start, 1)
        btn_row.addWidget(self.btn_stop)
        btn_row.addWidget(self.btn_copy_cli)
        root.addLayout(btn_row)

        # ===== 4. TIẾN TRÌNH & NHẬT KÝ =====
        log_panel = QFrame()
        log_panel.setObjectName("panel")
        log_v = QVBoxLayout(log_panel)
        log_v.setContentsMargins(12, 10, 12, 12)
        log_v.setSpacing(8)

        prog_row = QHBoxLayout()
        prog_row.setSpacing(10)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.lbl_status = QLabel("Sẵn sàng")
        self.lbl_status.setStyleSheet("color: #cbd5e1; font-weight: 600;")
        self.btn_clear = QPushButton("Xóa log")
        self.btn_clear.setObjectName("btnGhost")
        self.btn_clear.clicked.connect(lambda: self.log_view.clear())
        prog_row.addWidget(self.progress, 1)
        prog_row.addWidget(self.lbl_status)
        prog_row.addWidget(self.btn_clear)
        log_v.addLayout(prog_row)

        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("logView")
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(110)
        self.log_view.setMaximumBlockCount(4000)
        log_v.addWidget(self.log_view, 1)

        root.addWidget(log_panel, 1)

    def _on_toggle_pass_vis(self, checked: bool):
        self.ed_pass.setEchoMode(QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password)
        self.btn_eye.setText("Ẩn" if checked else "Hiện")

    def _load_gpus(self):
        prev_data = self.cb_gpu.currentData()
        self.cb_gpu.blockSignals(True)
        self.cb_gpu.clear()
        sg.set_hide_console(True)
        try:
            self.gpus = sg.list_nvidia_gpus()
        finally:
            sg.set_hide_console(False)

        for g in self.gpus:
            label = f"GPU {sg.format_gpu_label(g['index'], g)}"
            self.cb_gpu.addItem(label, ("nvenc", g["index"]))

        self.cb_gpu.addItem("CPU (libx264)", ("cpu", 0))

        if prev_data is not None:
            for i in range(self.cb_gpu.count()):
                if self.cb_gpu.itemData(i) == prev_data:
                    self.cb_gpu.setCurrentIndex(i)
                    break
        self.cb_gpu.blockSignals(False)
        self._sync_ui_state()

    def _on_mode_selected(self, mode_id: str):
        self.current_mode = mode_id
        for mid, card in self.mode_cards.items():
            card.set_selected(mid == mode_id)
        self._sync_ui_state()

    def _on_scope_changed(self):
        is_batch = self.rb_batch.isChecked()
        cur = self.ed_path.text().strip()
        if is_batch and os.path.isfile(cur):
            self.ed_path.setText(os.path.dirname(cur))
        self._refresh_target_count()

    def _browse_target(self):
        cur = self.ed_path.text().strip() or self.script_dir
        if self.rb_batch.isChecked():
            start_dir = cur if os.path.isdir(cur) else os.path.dirname(cur)
            picked = QFileDialog.getExistingDirectory(self, "Chọn thư mục chứa video", start_dir)
            if picked:
                self.ed_path.setText(picked)
        else:
            start_dir = os.path.dirname(cur) if os.path.isfile(cur) else cur
            exts = " ".join(f"*{e}" for e in sorted(sg.VIDEO_EXTENSIONS)) + " *.m3u8"
            picked, _ = QFileDialog.getOpenFileName(
                self, "Chọn file video", start_dir, f"Video / Playlist ({exts});;Tất cả (*.*)"
            )
            if picked:
                self.ed_path.setText(picked)

    def _refresh_target_count(self):
        p = self.ed_path.text().strip()
        if self.rb_batch.isChecked():
            if os.path.isdir(p):
                vids = sg.find_videos_same_dir(p)
                self.lbl_file_count.setText(f"{len(vids)} file video")
                self.lbl_file_count.setObjectName("badgeGreen")
            else:
                self.lbl_file_count.setText("Thư mục không tồn tại")
                self.lbl_file_count.setObjectName("badgeErr")
        else:
            if os.path.isfile(p):
                self.lbl_file_count.setText("File hợp lệ")
                self.lbl_file_count.setObjectName("badgeGreen")
            else:
                self.lbl_file_count.setText("Chưa chọn file")
                self.lbl_file_count.setObjectName("badgeWarn")
        self.lbl_file_count.style().unpolish(self.lbl_file_count)
        self.lbl_file_count.style().polish(self.lbl_file_count)

    def _sync_ui_state(self):
        mode = self.current_mode
        restore = self.btn_act_restore.isChecked()
        running = self.worker is not None and self.worker.isRunning()

        is_fmp4 = (mode == "fmp4")
        is_aes = (mode == "aes128")
        is_v6 = (mode == "v6")
        is_lossless = is_fmp4 or is_aes

        # Ẩn/hiện gọn gàng trên Tab Chính
        self.pass_container.setVisible(not is_fmp4)
        self.pass_container.setEnabled(not is_fmp4 and not running)

        hls_show = (not restore) and (is_lossless or self.chk_v6_m3u8.isChecked())
        self.hls_widget.setVisible(hls_show)
        self.hls_widget.setEnabled(hls_show and not running)

        self.chk_auto_fix.setVisible(is_lossless and not restore)
        self.chk_auto_fix.setEnabled(is_lossless and not restore and not running)

        self.chk_v6_m3u8.setVisible(is_v6 and not restore)
        self.chk_v6_m3u8.setEnabled(is_v6 and not restore and not running)

        # Tab Nâng cao
        self.chk_url_encode.setEnabled(hls_show and not running)
        aes_adv_on = is_aes and not restore and not running
        self.ed_aes_file.setEnabled(aes_adv_on)
        self.ed_aes_uri.setEnabled(aes_adv_on)

        auto_fix_adv = is_lossless and not restore and self.chk_auto_fix.isChecked() and not running
        self.chk_fix_10bit.setEnabled(auto_fix_adv)
        self.sp_max_seg.setEnabled(auto_fix_adv)

        can_test = (not self.chk_overwrite.isChecked()) and (not restore) and (not running)
        self.sp_test_sec.setEnabled(can_test)
        if self.chk_overwrite.isChecked() and self.sp_test_sec.value() > 0:
            self.sp_test_sec.setValue(0)
        self.chk_force.setEnabled(not running)

        # Kiểm tra ghi chú TCC/GPU
        gpu_note = ""
        gpu_data = self.cb_gpu.currentData()
        if gpu_data and gpu_data[0] == "nvenc":
            g_idx = gpu_data[1]
            g_info = next((g for g in self.gpus if g["index"] == g_idx), None)
            if g_info and (g_info.get("driver_model", "").upper() == "TCC" or "V100" in g_info.get("name", "").upper()):
                gpu_note = " | Tesla V100 TCC: libplacebo tự dùng Vulkan WDDM, khuyên dùng 2–3 luồng."

        # Cập nhật nút chính + thanh tóm tắt
        self.btn_start.setProperty("restore", restore)
        self.btn_start.style().unpolish(self.btn_start)
        self.btn_start.style().polish(self.btn_start)

        out_txt = "ghi đè file gốc" if self.chk_overwrite.isChecked() else "xuất ra thư mục con"
        if restore:
            self.btn_start.setText("Bắt đầu khôi phục về MP4 gốc")
            if is_fmp4:
                summary = f"Khôi phục fMP4 -> MP4 chuẩn bằng -c copy (0% mất chất lượng, {out_txt})."
            elif is_aes:
                summary = f"Giải mã HLS AES-128 offline bằng Passphrase -> MP4 gốc (-c copy, {out_txt})."
            else:
                summary = f"Khôi phục Scramble v6 (20×15) -> MP4 chuẩn ({out_txt}).{gpu_note}"
        else:
            if is_fmp4:
                self.btn_start.setText("Tạo .m3u8 + fMP4 Lossless")
                summary = f"Remux -c copy sang fMP4 + .m3u8 (~{self.sp_hls_time.value()}s tự co giãn, 0% mất chất lượng, {out_txt}) — sẵn sàng cho rclone crypt.{gpu_note}"
            elif is_aes:
                self.btn_start.setText("Mã hóa HLS AES-128 Lossless")
                summary = f"Mã hóa AES-128 (-c copy) sang .ts + .m3u8 (~{self.sp_hls_time.value()}s, 0% mất chất lượng, {out_txt}).{gpu_note}"
            else:
                self.btn_start.setText("Bắt đầu Scramble v6")
                m3u8_part = f" + fMP4 .m3u8 ({self.sp_hls_time.value()}s)" if self.chk_v6_m3u8.isChecked() else " (chỉ MP4)"
                summary = f"Scramble lưới 20×15{m3u8_part} ({out_txt}) — xem trực tiếp trên Google Drive + Tampermonkey.{gpu_note}"

        self.lbl_banner.setText(summary)

    def _collect_config(self, dry_run: bool) -> dict:
        gpu_data = self.cb_gpu.currentData() or ("cpu", 0)
        use_nvenc = (gpu_data[0] == "nvenc")
        gpu_index = int(gpu_data[1]) if use_nvenc else 0
        return {
            "mode": self.current_mode,
            "restore": self.btn_act_restore.isChecked(),
            "batch_mode": self.rb_batch.isChecked(),
            "target_path": self.ed_path.text().strip(),
            "overwrite": self.chk_overwrite.isChecked(),
            "hls_time": self.sp_hls_time.value(),
            "test_seconds": 0 if self.chk_overwrite.isChecked() else self.sp_test_sec.value(),
            "url_encode_m3u8_uri": self.chk_url_encode.isChecked(),
            "create_m3u8": self.chk_v6_m3u8.isChecked(),
            "passphrase": self.ed_pass.text(),
            "aes_key_filename": self.ed_aes_file.text().strip() or sg.AES_KEY_FILENAME,
            "aes_key_uri": self.ed_aes_uri.text().strip(),
            "use_nvenc": use_nvenc,
            "gpu_index": gpu_index,
            "gpu_label": self.cb_gpu.currentText(),
            "workers": self.sp_workers.value(),
            "auto_reencode_broken": self.chk_auto_fix.isChecked(),
            "reencode_h264_10bit": self.chk_fix_10bit.isChecked(),
            "max_segment_reencode_sec": self.sp_max_seg.value(),
            "force": self.chk_force.isChecked(),
            "dry_run": dry_run,
        }

    def _build_cli_command(self) -> str:
        cfg = self._collect_config(dry_run=False)
        parts = ["python", "scramble_gdrive.py"]
        if cfg["mode"] == "fmp4":
            parts += ["--lossless", "--fmp4-only"]
        elif cfg["mode"] == "aes128":
            parts += ["--lossless", "--aes128"]
        else:
            parts += ["--visual-v6"]

        if cfg["restore"]:
            parts.append("--restore")
        if cfg["batch_mode"]:
            if os.path.normcase(cfg["target_path"]) != os.path.normcase(self.script_dir):
                parts += ["--dir", cfg["target_path"]]
        else:
            parts += ["--input", cfg["target_path"]]

        parts.append("--overwrite" if cfg["overwrite"] else "--no-overwrite")
        if not cfg["restore"]:
            if cfg["mode"] == "v6" and not cfg["create_m3u8"]:
                parts.append("--no-m3u8")
            else:
                parts += ["--hls-time", str(cfg["hls_time"])]
            if not cfg["url_encode_m3u8_uri"]:
                parts.append("--raw-m3u8-uri")

        if cfg["mode"] in ("aes128", "v6") and cfg["passphrase"] != sg.PASSPHRASE:
            parts += ["--passphrase", "<PASSPHRASE>"]
        if cfg["mode"] == "aes128" and not cfg["restore"]:
            if cfg["aes_key_filename"] != sg.AES_KEY_FILENAME:
                parts += ["--aes-key-file", cfg["aes_key_filename"]]
            if cfg["aes_key_uri"]:
                parts += ["--aes-key-uri", cfg["aes_key_uri"]]

        if cfg["use_nvenc"]:
            parts += ["--gpu", str(cfg["gpu_index"])]
        else:
            parts.append("--cpu")
        if cfg["workers"] > 1:
            parts += ["--workers", str(cfg["workers"])]

        if cfg["mode"] in ("fmp4", "aes128") and not cfg["restore"]:
            if not cfg["auto_reencode_broken"]:
                parts.append("--no-auto-fix")
            else:
                if cfg["reencode_h264_10bit"]:
                    parts.append("--fix-10bit")
                if cfg["max_segment_reencode_sec"] > 0:
                    parts += ["--max-seg-sec", str(cfg["max_segment_reencode_sec"])]
        if cfg["test_seconds"] > 0:
            parts += ["--test-seconds", str(cfg["test_seconds"])]
        if cfg["force"]:
            parts.append("--force")

        return " ".join(shlex.quote(p) if (" " in p or any(c in p for c in "[]()#")) else p for p in parts)

    def _copy_cli_command(self):
        cmd = self._build_cli_command()
        QApplication.clipboard().setText(cmd)
        self._append_log(f"[CLI] Đã copy lệnh: {cmd}")

    def _append_log(self, msg: str):
        esc = html.escape(msg)
        color = "#e2e8f0"
        if "[LỖI" in msg:
            color = "#f87171"
        elif "XONG -" in msg or "TỔNG KẾT" in msg:
            color = "#4ade80"
        elif "[TỰ SỬA]" in msg or "[CẢNH BÁO]" in msg or "[LƯU Ý" in msg or "[ĐÃ DỪNG" in msg:
            color = "#fbbf24"
        elif "[BỎ QUA]" in msg:
            color = "#94a3b8"
        elif "[BẮT ĐẦU]" in msg or "[CLI]" in msg or msg.startswith("===="):
            color = "#38bdf8"
        self.log_view.appendHtml(f'<span style="color:{color}; white-space:pre-wrap;">{esc}</span>')
        sb = self.log_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _set_running_ui(self, running: bool):
        for w in (
            self.card_fmp4, self.card_aes, self.card_v6,
            self.btn_act_encode, self.btn_act_restore,
            self.rb_batch, self.rb_single, self.ed_path, self.btn_browse,
            self.chk_overwrite, self.cb_gpu, self.btn_refresh_gpu, self.sp_workers,
            self.btn_dry, self.btn_start,
        ):
            w.setEnabled(not running)
        self.btn_stop.setEnabled(running)
        self._sync_ui_state()

    def _start_job(self, dry_run: bool):
        if self.worker is not None and self.worker.isRunning():
            return

        cfg = self._collect_config(dry_run=dry_run)
        if cfg["mode"] in ("aes128", "v6") and not cfg["passphrase"]:
            QMessageBox.warning(self, "Thiếu mật khẩu", "Vui lòng nhập Passphrase trước khi chạy chế độ này.")
            return

        if cfg["batch_mode"] and not os.path.isdir(cfg["target_path"]):
            QMessageBox.warning(self, "Thư mục không tồn tại", f"Không tìm thấy thư mục:\n{cfg['target_path']}")
            return
        if not cfg["batch_mode"] and not os.path.isfile(cfg["target_path"]):
            QMessageBox.warning(self, "File không tồn tại", f"Không tìm thấy file:\n{cfg['target_path']}")
            return

        if not dry_run and cfg["overwrite"]:
            count_txt = (
                f"{len(sg.find_videos_same_dir(cfg['target_path']))} file video"
                if cfg["batch_mode"] else os.path.basename(cfg["target_path"])
            )
            ans = QMessageBox.question(
                self,
                "Xác nhận ghi đè file gốc",
                f"Bạn chuẩn bị chạy với tùy chọn GHI ĐÈ TRỰC TIẾP:\n\n"
                f"• Tác vụ: {self.lbl_banner.text()}\n"
                f"• Đối tượng: {count_txt}\n"
                f"• Thiết bị: {cfg['gpu_label']} ({cfg['workers']} luồng)\n\n"
                f"Tiếp tục thực hiện?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        self._save_settings()
        self.progress.setValue(0)
        self.lbl_status.setText("Đang quét..." if dry_run else "Đang khởi chạy...")

        self.worker = JobWorker(cfg, self)
        self.worker.log_signal.connect(self._append_log)
        self.worker.progress_signal.connect(self._on_progress)
        self.worker.finished_signal.connect(self._on_finished)
        self._set_running_ui(True)
        self.worker.start()

    def _stop_job(self):
        if self.worker is not None and self.worker.isRunning():
            self.btn_stop.setEnabled(False)
            self.lbl_status.setText("Đang dừng & dọn file tạm...")
            self._append_log("[ĐÃ DỪNG] Đang gửi lệnh dừng an toàn tới FFmpeg...")
            self.worker.request_stop()

    def _on_progress(self, done: int, total: int, processed: int, skipped: int, failed: int):
        if total > 0:
            self.progress.setRange(0, total)
            self.progress.setValue(done)
            self.lbl_status.setText(f"{done}/{total} · Xong {processed} · Bỏ qua {skipped} · Lỗi {failed}")
        else:
            self.progress.setRange(0, 1)
            self.progress.setValue(1)
            self.lbl_status.setText("0 file video")

    def _on_finished(self, summary: dict):
        self._set_running_ui(False)
        self._refresh_target_count()
        tag = "Đã dừng" if summary["cancelled"] else "Hoàn tất"
        self.lbl_status.setText(
            f"{tag} ({summary['elapsed']:.1f}s) · Xong {summary['processed']} · Bỏ qua {summary['skipped']} · Lỗi {summary['failed']}"
        )

    def _save_settings(self):
        s = self.settings
        s.setValue("mode", self.current_mode)
        s.setValue("restore", self.btn_act_restore.isChecked())
        s.setValue("batch_mode", self.rb_batch.isChecked())
        s.setValue("target_path", self.ed_path.text().strip())
        s.setValue("overwrite", self.chk_overwrite.isChecked())
        s.setValue("hls_time", self.sp_hls_time.value())
        s.setValue("url_encode", self.chk_url_encode.isChecked())
        s.setValue("v6_m3u8", self.chk_v6_m3u8.isChecked())
        s.setValue("aes_key_filename", self.ed_aes_file.text().strip())
        s.setValue("aes_key_uri", self.ed_aes_uri.text().strip())
        s.setValue("workers", self.sp_workers.value())
        s.setValue("auto_fix", self.chk_auto_fix.isChecked())
        s.setValue("fix_10bit", self.chk_fix_10bit.isChecked())
        s.setValue("max_seg", self.sp_max_seg.value())
        s.setValue("remember_pass", self.chk_remember_pass.isChecked())
        if self.chk_remember_pass.isChecked():
            s.setValue("passphrase", self.ed_pass.text())
        else:
            s.remove("passphrase")
        gpu_data = self.cb_gpu.currentData()
        if gpu_data:
            s.setValue("gpu_kind", gpu_data[0])
            s.setValue("gpu_index", gpu_data[1])

    def _load_settings(self):
        s = self.settings
        mode = str(s.value("mode", "fmp4"))
        if mode not in self.mode_cards:
            mode = "fmp4"
        self._on_mode_selected(mode)

        restore = s.value("restore", False, type=bool)
        self.btn_act_restore.setChecked(restore)
        self.btn_act_encode.setChecked(not restore)

        batch = s.value("batch_mode", True, type=bool)
        self.rb_batch.setChecked(batch)
        self.rb_single.setChecked(not batch)

        saved_path = str(s.value("target_path", self.script_dir))
        if saved_path and os.path.exists(saved_path):
            self.ed_path.setText(saved_path)

        self.chk_overwrite.setChecked(s.value("overwrite", True, type=bool))
        self.sp_hls_time.setValue(s.value("hls_time", sg.HLS_TIME, type=int))
        self.chk_url_encode.setChecked(s.value("url_encode", True, type=bool))
        self.chk_v6_m3u8.setChecked(s.value("v6_m3u8", True, type=bool))
        self.ed_aes_file.setText(str(s.value("aes_key_filename", sg.AES_KEY_FILENAME)))
        self.ed_aes_uri.setText(str(s.value("aes_key_uri", sg.AES_KEY_URI)))
        self.sp_workers.setValue(s.value("workers", 1, type=int))
        self.chk_auto_fix.setChecked(s.value("auto_fix", True, type=bool))
        self.chk_fix_10bit.setChecked(s.value("fix_10bit", False, type=bool))
        self.sp_max_seg.setValue(s.value("max_seg", 0, type=int))

        remember = s.value("remember_pass", False, type=bool)
        self.chk_remember_pass.setChecked(remember)
        if remember and s.contains("passphrase"):
            self.ed_pass.setText(str(s.value("passphrase", sg.PASSPHRASE)))

        gpu_kind = s.value("gpu_kind", None)
        gpu_idx = s.value("gpu_index", None)
        if gpu_kind is not None and gpu_idx is not None:
            target = (str(gpu_kind), int(gpu_idx))
            for i in range(self.cb_gpu.count()):
                if self.cb_gpu.itemData(i) == target:
                    self.cb_gpu.setCurrentIndex(i)
                    break

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            ans = QMessageBox.question(
                self,
                "Đang xử lý video",
                "Đang có tiến trình FFmpeg chạy. Bạn muốn dừng an toàn và thoát?\n"
                "(File đang làm dở sẽ hủy file tạm, giữ nguyên file gốc.)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.worker.request_stop()
            self.worker.wait(8000)
        self._save_settings()
        event.accept()


def _apply_dark_theme(app: QApplication):
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#171c25"))
    pal.setColor(QPalette.ColorRole.WindowText, QColor("#e2e8f0"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#253042"))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#171c25"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#1e293b"))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#f8fafc"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#f8fafc"))
    pal.setColor(QPalette.ColorRole.Button, QColor("#2d3a4f"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor("#f8fafc"))
    pal.setColor(QPalette.ColorRole.BrightText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.Link, QColor("#38bdf8"))
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#0284c7"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.Mid, QColor("#94a3b8"))
    pal.setColor(QPalette.ColorRole.Dark, QColor("#64748b"))
    pal.setColor(QPalette.ColorRole.Light, QColor("#cbd5e1"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#64748b"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#64748b"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor("#64748b"))
    app.setPalette(pal)
    app.setStyleSheet(DARK_STYLE)


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    _apply_dark_theme(app)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
