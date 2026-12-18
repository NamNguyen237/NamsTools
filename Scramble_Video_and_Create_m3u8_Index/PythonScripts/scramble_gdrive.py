import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid

COLS, ROWS = 20, 15  # 300 ô: 96x72 (1080p), 64x48 (720p), 32x24 (360p) - khớp khối nén 8x8/16x16 của Drive
SCRAMBLE_TAG = "[SCRAMBLED:v6:20x15]"
LOSSLESS_FMP4_TAG = "[LOSSLESS:fmp4]"
TEMP_PREFIX = ".__scramble_tmp_"
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".ts", ".flv"}
FMP4_COPY_VIDEO_CODECS = {"h264", "hevc", "av1"}
TS_COPY_VIDEO_CODECS = {"h264", "hevc", "mpeg2video"}

# ==================== CẤU HÌNH NHANH ====================
PASSPHRASE = "mat-khau-bi-mat-123"

# --- Chọn chế độ xử lý (Toggle bằng Boolean) ---
LOSSLESS_COPY_MODE = False    # False = Scramble hình ảnh v6 (20x15 + lật ô + đảo màu, re-encode, xem được trực tiếp trên drive.google.com + Tampermonkey)
                              # True  = Copy bit-by-bit (-c copy, 0% mất chất lượng, 1-2 giây/file, tối ưu xem qua WebDAV)
LOSSLESS_AES128 = True        # Chỉ có tác dụng khi LOSSLESS_COPY_MODE = True:
                              #   True  = Mã hóa HLS AES-128 single-file byte-range (.ts + .m3u8) từ PASSPHRASE (không cần rclone crypt)
                              #   False = Remux thuần fMP4 single-file byte-range (.mp4 + .m3u8) để upload qua rclone crypt / Alist Crypt
RESTORE_MODE = False          # False = Mã hóa / Đóng gói | True = Khôi phục về video MP4 gốc

# --- Chọn GPU & Đa luồng (hỗ trợ Dual-GPU RTX + Tesla V100 TCC) ---
USE_NVENC = True              # True = GPU NVIDIA (h264_nvenc) | False = CPU (libx264) (dùng cho v6 và fallback sửa file dị)
GPU_INDEX = -1                # -1 = Tự quét bằng nvidia-smi (hiện menu chọn nếu >= 2 GPU; tự dùng GPU 0 nếu chỉ có 1 card)
                              #  0, 1, ... = Cố định chỉ số GPU theo nvidia-smi để chạy tự động không cần bấm chọn
MAX_WORKERS = 1               # Số video chạy song song (mặc định 1; có thể tăng 2-3 khi chọn Tesla V100 với 3 nhân NVENC)

# --- Tùy chọn chung ---
BATCH_SAME_DIR = True         # True = Xử lý hàng loạt video cùng cấp thư mục với script | False = Chỉ chạy 1 file SINGLE_INPUT_FILE
OVERWRITE_ORIGINAL = True     # True = Ghi đè trực tiếp sau khi xong từng file (không tốn gấp đôi ổ cứng)
                              # False = Xuất sang thư mục con (scrambled_out / lossless_out / restored_out)
CREATE_M3U8 = True            # Tạo byte-range .m3u8 cùng tên (chế độ v6: bật/tắt tùy ý; chế độ Lossless luôn xuất kèm .m3u8)
HLS_TIME = 4                  # Độ dài mỗi đoạn byte-range (giây), mặc định 4s tối ưu tua nhanh qua WebDAV
URL_ENCODE_M3U8_URI = True    # True = Percent-encode tên file trong .m3u8 (chuẩn RFC 8216 cho WebDAV/HTTP khi tên có dấu cách, [], emoji, tiếng Nhật/Trung)
AES_KEY_FILENAME = "hls_aes128.key"  # Tên file khóa 16-byte tạo tự động khi dùng LOSSLESS_AES128=True
AES_KEY_URI = ""              # Để trống = dùng AES_KEY_FILENAME; hoặc đặt URL riêng (vd: "http://127.0.0.1:8765/hls_aes128.key") để không upload key lên Drive
AUTO_REENCODE_BROKEN_LOSSLESS = True  # Chỉ áp dụng khi LOSSLESS_COPY_MODE=True:
                              #   True  = Cho keyframe tự co giãn thoải mái với -c copy (0% mất chất lượng);
                              #           CHỈ tự re-encode riêng file dị (codec không copy được, lỗi cấu trúc/DTS,
                              #           hoặc video >=30s mà chỉ có đúng 1 keyframe duy nhất)
                              #   False = Thuần -c copy 100%, không bao giờ tự re-encode (chỉ cảnh báo / giữ gốc nếu lỗi)
REENCODE_H264_10BIT = False   # Khi AUTO_REENCODE_BROKEN_LOSSLESS=True:
                              #   False = Giữ H.264 10-bit (-c copy, Infuse/VidHub/mpv/VLC xem OK, chỉ in lưu ý)
                              #   True  = Tự chuyển H.264 10-bit về 8-bit để xem được cả trên trình duyệt web (hls.js)
MAX_SEGMENT_REENCODE_SEC = 0  # 0 = Tự co giãn keyframe không giới hạn (chỉ chặn ca 1 keyframe duy nhất)
                              # >0 = Tự re-encode nếu có đoạn byte-range dài vượt quá N giây (vd: 30)
TEST_SECONDS = 0              # >0 chỉ xuất thử N giây đầu (bắt buộc OVERWRITE_ORIGINAL=False để bảo vệ file gốc)
FORCE_PROCESS = False         # False = Tự bỏ qua file đã ở đúng trạng thái (chống xử lý đè 2 lần / restore nhầm video gốc)
                              # True  = Ép xử lý kể cả khi thiếu tag (vd: restore file scramble v6 cũ chưa gắn tag)
DRY_RUN = False               # True = Chỉ liệt kê file nào sẽ xử lý / bỏ qua, không chỉnh sửa gì trên ổ cứng

SINGLE_INPUT_FILE = "dot-abyss-cheryl-scene_1080p.mp4"  # Chỉ dùng khi BATCH_SAME_DIR = False
# ========================================================

_print_lock = threading.Lock()
_key_file_lock = threading.Lock()
_proc_lock = threading.Lock()
_active_procs: set[subprocess.Popen] = set()
_log_callback = None
_hide_subprocess_window = False


def set_log_callback(callback):
    """Đăng ký callback nhận log theo thời gian thực (dùng cho GUI)."""
    global _log_callback
    _log_callback = callback


def set_hide_console(hide: bool):
    """Ẩn cửa sổ console đen khi gọi ffmpeg/ffprobe/nvidia-smi trên Windows (dùng cho GUI)."""
    global _hide_subprocess_window
    _hide_subprocess_window = bool(hide)


def _win_no_window_kwargs() -> dict:
    if _hide_subprocess_window and os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW"):
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def _log(msg: str):
    with _print_lock:
        if _log_callback is not None:
            _log_callback(msg)
        else:
            print(msg, flush=True)


def _kill_and_wait(proc: subprocess.Popen, timeout: float = 3.0):
    """Dừng tiến trình FFmpeg và luôn chờ tiến trình thoát hẳn để Windows nhả khóa file trước khi xóa file tạm."""
    if proc.poll() is None:
        try:
            proc.terminate()
        except OSError:
            pass
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except OSError:
            pass
        try:
            proc.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, OSError):
            pass


def _terminate_active_procs():
    with _proc_lock:
        procs = list(_active_procs)
    for proc in procs:
        if proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
    deadline = time.monotonic() + 3.0
    for proc in procs:
        if proc.poll() is None:
            remaining = max(0.1, deadline - time.monotonic())
            _kill_and_wait(proc, timeout=remaining)


def _build_ffmpeg_env(use_nvenc: bool) -> dict | None:
    if not use_nvenc:
        return None
    env = os.environ.copy()
    # Đảm bảo thứ tự chỉ số GPU của CUDA/NVDEC/NVENC khớp 1-1 với chỉ số PCI trong nvidia-smi
    env["CUDA_DEVICE_ORDER"] = "PCI_BUS_ID"
    return env


def _run_ffmpeg(
    cmd: list[str],
    cwd: str | None = None,
    stop_event: threading.Event | None = None,
    use_nvenc: bool = False,
):
    if stop_event is not None and stop_event.is_set():
        raise InterruptedError("Đã dừng theo yêu cầu người dùng")

    gui_mode = _log_callback is not None
    popen_kwargs = dict(cwd=cwd, env=_build_ffmpeg_env(use_nvenc), **_win_no_window_kwargs())
    stderr_lines: list[str] = []
    reader_thread: threading.Thread | None = None

    if gui_mode:
        popen_kwargs["stdout"] = subprocess.DEVNULL
        popen_kwargs["stderr"] = subprocess.PIPE

    proc = subprocess.Popen(cmd, **popen_kwargs)
    if gui_mode and proc.stderr is not None:
        def _drain_stderr():
            try:
                for raw in proc.stderr:
                    txt = raw.decode("utf-8", errors="replace").strip()
                    if txt:
                        stderr_lines.append(txt)
                        if len(stderr_lines) > 30:
                            del stderr_lines[0]
            except OSError:
                pass
        reader_thread = threading.Thread(target=_drain_stderr, daemon=True)
        reader_thread.start()

    with _proc_lock:
        _active_procs.add(proc)
    try:
        while True:
            try:
                rc = proc.wait(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                if stop_event is not None and stop_event.is_set():
                    _kill_and_wait(proc, timeout=3.0)
                    raise InterruptedError("Đã dừng theo yêu cầu người dùng")
        if reader_thread is not None:
            reader_thread.join(timeout=1.0)
        if stop_event is not None and stop_event.is_set():
            raise InterruptedError("Đã dừng theo yêu cầu người dùng")
        if rc != 0:
            if stderr_lines:
                tail = " | ".join(stderr_lines[-3:])
                raise subprocess.CalledProcessError(rc, cmd, stderr=tail)
            raise subprocess.CalledProcessError(rc, cmd)
    except KeyboardInterrupt:
        _kill_and_wait(proc, timeout=3.0)
        raise
    finally:
        with _proc_lock:
            _active_procs.discard(proc)
        if proc.stderr is not None:
            try:
                proc.stderr.close()
            except OSError:
                pass


def list_nvidia_gpus() -> list[dict]:
    """Quét danh sách GPU NVIDIA qua nvidia-smi (chỉ số PCI, tên, VRAM, chế độ WDDM/TCC)."""
    cmd = [
        "nvidia-smi",
        "--query-gpu=index,name,memory.total,driver_model.current",
        "--format=csv,noheader,nounits",
    ]
    try:
        out = subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL, **_win_no_window_kwargs())
    except (FileNotFoundError, subprocess.CalledProcessError, OSError):
        return []

    gpus = []
    for raw_line in out.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2:
            continue
        try:
            idx = int(parts[0])
        except ValueError:
            continue
        name = parts[1]
        mem = parts[2] if len(parts) > 2 else "?"
        drv = parts[3] if len(parts) > 3 else ""
        if drv.lower() in ("[n/a]", "n/a", "[not supported]"):
            drv = ""
        gpus.append({
            "index": idx,
            "name": name,
            "memory_mib": mem,
            "driver_model": drv,
        })
    gpus.sort(key=lambda g: g["index"])
    return gpus


def format_gpu_label(gpu_index: int, gpu_info: dict | None) -> str:
    if not gpu_info:
        return f"GPU #{gpu_index}"
    details = []
    if gpu_info.get("memory_mib") and gpu_info["memory_mib"] != "?":
        details.append(f"{gpu_info['memory_mib']} MiB")
    if gpu_info.get("driver_model"):
        details.append(gpu_info["driver_model"])
    suffix = f" ({', '.join(details)})" if details else ""
    return f"[{gpu_info['index']}] {gpu_info['name']}{suffix}"


def select_gpu(gpu_index: int, use_nvenc: bool, interactive: bool = True) -> tuple[int, dict | None]:
    """Chọn GPU NVIDIA trước khi chạy: tự chọn nếu có 1 card, hiện menu nếu >=2 card và gpu_index=-1."""
    if not use_nvenc:
        return 0, None

    gpus = list_nvidia_gpus()
    by_idx = {g["index"]: g for g in gpus}

    if gpu_index >= 0:
        if gpus and gpu_index not in by_idx:
            avail = ", ".join(format_gpu_label(g["index"], g) for g in gpus)
            raise ValueError(f"GPU_INDEX={gpu_index} không tồn tại. Danh sách GPU tìm thấy: {avail}")
        return gpu_index, by_idx.get(gpu_index)

    # gpu_index < 0 (-1): tự động quét
    if not gpus:
        return 0, None
    if len(gpus) == 1:
        return gpus[0]["index"], gpus[0]

    # >= 2 GPU: hiện menu nếu có terminal tương tác
    default_idx = gpus[0]["index"]
    if not interactive or not sys.stdin.isatty():
        _log(f"[GPU] Tìm thấy {len(gpus)} GPU nhưng không có terminal tương tác -> tự dùng {format_gpu_label(default_idx, gpus[0])}")
        return default_idx, gpus[0]

    print("\n" + "=" * 76)
    print("CHỌN GPU NVIDIA CHO NVDEC / NVENC (CUDA_DEVICE_ORDER=PCI_BUS_ID):")
    for g in gpus:
        tip = ""
        if g.get("driver_model", "").upper() == "TCC" or "V100" in g["name"].upper():
            tip = "  <-- Khuyên dùng 2-3 workers (libplacebo tự dùng Vulkan WDDM)"
        print(f"  {format_gpu_label(g['index'], g)}{tip}")
    print("=" * 76)

    valid_str = "/".join(str(g["index"]) for g in gpus)
    while True:
        choice = input(f"Nhập chỉ số GPU ({valid_str}) [Enter = {default_idx}]: ").strip()
        if not choice:
            return default_idx, by_idx[default_idx]
        try:
            picked = int(choice)
        except ValueError:
            print(f"Giá trị không hợp lệ. Vui lòng nhập một trong các số: {valid_str}")
            continue
        if picked in by_idx:
            return picked, by_idx[picked]
        print(f"Không có GPU #{picked}. Vui lòng chọn: {valid_str}")


def derive_seed(passphrase: str) -> int:
    digest = hashlib.sha256(passphrase.encode("utf-8")).digest()
    return struct.unpack(">I", digest[:4])[0]


def derive_aes128_key(passphrase: str) -> bytes:
    """Dẫn xuất khóa 16 byte (AES-128) xác định từ PASSPHRASE để có thể khôi phục offline bất cứ lúc nào."""
    return hashlib.sha256(f"hls-aes128-key-v1:{passphrase}".encode("utf-8")).digest()[:16]


def mulberry32(seed: int):
    a = seed & 0xFFFFFFFF

    def next_u32():
        nonlocal a
        a = (a + 0x6D2B79F5) & 0xFFFFFFFF
        t = ((a ^ (a >> 15)) * (1 | a)) & 0xFFFFFFFF
        t = (t + (((t ^ (t >> 7)) * (61 | t)) & 0xFFFFFFFF)) ^ t
        t &= 0xFFFFFFFF
        return (t ^ (t >> 14)) & 0xFFFFFFFF

    return next_u32


def build_scramble_maps(passphrase: str, total: int, inverse: bool = False):
    rng = mulberry32(derive_seed(passphrase))
    perm = list(range(total))
    for i in range(total - 1, 0, -1):
        j = rng() % (i + 1)
        perm[i], perm[j] = perm[j], perm[i]

    # Chỉ giữ Bit 0: lật ngang | Bit 1: lật dọc (màu xử lý đồng nhất toàn khung để chống bàn cờ khi Drive nén)
    flags = [rng() & 3 for _ in range(total)]

    if not inverse:
        return perm, flags

    inv_perm = [0] * total
    inv_flags = [0] * total
    for dst, src in enumerate(perm):
        inv_perm[src] = dst
        inv_flags[src] = flags[dst]
    return inv_perm, inv_flags


def detect_aes128_playlist(media_path: str) -> str | None:
    """Nếu file .ts có file .m3u8 cùng tên chứa #EXT-X-KEY:METHOD=AES-128 thì trả về đường dẫn .m3u8."""
    ext = os.path.splitext(media_path)[1].lower()
    if ext == ".m3u8":
        m3u8_path = media_path
    elif ext == ".ts":
        m3u8_path = os.path.splitext(media_path)[0] + ".m3u8"
    else:
        return None

    if not os.path.isfile(m3u8_path):
        return None
    try:
        with open(m3u8_path, "r", encoding="utf-8") as f:
            head = f.read(4096)
        if "#EXTM3U" in head and "#EXT-X-KEY:METHOD=AES-128" in head:
            return m3u8_path
    except OSError:
        pass
    return None


def get_media_info(input_path: str) -> dict:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries",
        "format=duration:format_tags=comment:stream=codec_type,codec_name,width,height,pix_fmt:stream_tags=rotate:stream_side_data=rotation",
        "-of", "json", input_path,
    ]
    info = json.loads(subprocess.check_output(cmd, **_win_no_window_kwargs()))
    w = h = 0
    video_codec = None
    pix_fmt = ""
    audio_codec = None

    for s in info.get("streams", []):
        if s.get("codec_type") == "video" and not w:
            w, h = int(s["width"]), int(s["height"])
            video_codec = s.get("codec_name")
            pix_fmt = str(s.get("pix_fmt") or "")
            rot = int(round(float(s.get("tags", {}).get("rotate", 0))))
            for sd in s.get("side_data_list", []):
                if "rotation" in sd:
                    rot = int(round(float(sd["rotation"])))
            if abs(rot) % 180 == 90:
                w, h = h, w
        elif s.get("codec_type") == "audio" and not audio_codec:
            audio_codec = s.get("codec_name")

    fmt = info.get("format", {})
    tags = fmt.get("tags", {}) or {}
    comment = ""
    for k, v in tags.items():
        if k.lower() == "comment":
            comment = str(v)
            break

    try:
        duration = float(fmt.get("duration", 0) or 0)
    except (TypeError, ValueError):
        duration = 0.0

    is_10bit = any(tok in pix_fmt.lower() for tok in ("10le", "10be", "p010", "12le", "12be"))

    return {
        "width": w,
        "height": h,
        "video_codec": video_codec,
        "pix_fmt": pix_fmt,
        "is_10bit": is_10bit,
        "audio_codec": audio_codec,
        "comment": comment,
        "is_scrambled": SCRAMBLE_TAG in comment,
        "is_lossless_fmp4": LOSSLESS_FMP4_TAG in comment,
        "duration": duration,
    }


def write_scramble_shader(
    shader_path: str,
    cols: int,
    rows: int,
    perm: list[int],
    flags: list[int],
    inverse: bool = False,
):
    total = cols * rows
    packed_str = ", ".join(str(p | (f << 12)) for p, f in zip(perm, flags))
    mode_label = "Unscramble/Restore" if inverse else "Scramble"
    glsl = f"""//!DESC Grid {mode_label} v6 {cols}x{rows} + Per-Tile Flip + Global Invert-BGR
//!HOOK MAIN
//!BIND HOOKED

const int DATA[{total}] = int[{total}]({packed_str});

vec4 hook() {{
    vec2 tileSize = HOOKED_size / vec2({cols}.0, {rows}.0);
    vec2 px = clamp(floor(HOOKED_pos * HOOKED_size), vec2(0.0), HOOKED_size - 1.0);
    vec2 dstTile = clamp(floor(px / tileSize), vec2(0.0), vec2({cols - 1}.0, {rows - 1}.0));
    vec2 localPx = px - dstTile * tileSize;
    int dstIdx = int(dstTile.y) * {cols} + int(dstTile.x);
    int packed = DATA[dstIdx];
    int srcIdx = packed & 4095;
    int f = packed >> 12;

    if ((f & 1) != 0) localPx.x = (tileSize.x - 1.0) - localPx.x;
    if ((f & 2) != 0) localPx.y = (tileSize.y - 1.0) - localPx.y;

    vec2 srcTile = vec2(float(srcIdx % {cols}), float(srcIdx / {cols}));
    vec2 srcPx = srcTile * tileSize + localPx;
    vec4 col = HOOKED_tex((srcPx + 0.5) / HOOKED_size);

    // Đảo âm bản + hoán đổi R<->B toàn khung (tự nghịch đảo, giữ nguyên kênh G sắc nét)
    vec3 rgb = 1.0 - clamp(col.rgb, 0.0, 1.0).bgr;
    return vec4(rgb, col.a);
}}
"""
    with open(shader_path, "w", encoding="utf-8") as f:
        f.write(glsl)


def rewrite_m3u8_playlist(
    m3u8_path: str,
    old_media_name: str,
    new_media_name: str,
    media_file_path: str | None = None,
    url_encode: bool = True,
    require_map: bool = True,
) -> dict:
    """Viết lại URI trong .m3u8 đồng thời kiểm tra chặt cấu trúc byte-range và trả về thống kê segment."""
    target_uri = urllib.parse.quote(new_media_name, safe=".-_~") if url_encode else new_media_name
    with open(m3u8_path, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()

    file_size = os.path.getsize(media_file_path) if (media_file_path and os.path.isfile(media_file_path)) else None
    rewritten = []
    has_map = False
    has_byterange = False
    has_endlist = False
    target_duration = 0
    seg_durations: list[float] = []
    last_end_offset = 0

    for line in lines:
        if line.startswith("#EXT-X-TARGETDURATION:"):
            try:
                target_duration = int(float(line.split(":", 1)[1].strip()))
            except ValueError:
                pass
        elif line.startswith("#EXT-X-MAP:"):
            has_map = True
            m_br = re.search(r'BYTERANGE="(\d+)@(\d+)"', line)
            if m_br and file_size is not None:
                br_len, br_off = int(m_br.group(1)), int(m_br.group(2))
                if br_len <= 0 or br_off < 0 or br_off + br_len > file_size:
                    raise RuntimeError(f"Cấu trúc EXT-X-MAP byte-range vượt kích thước file ({br_off}+{br_len} > {file_size})")
                last_end_offset = max(last_end_offset, br_off + br_len)
            line = line.replace(f'URI="{old_media_name}"', f'URI="{target_uri}"')
        elif line.startswith("#EXTINF:"):
            raw_dur = line.split(":", 1)[1].split(",", 1)[0].strip()
            try:
                d_val = float(raw_dur)
                if d_val > 0:
                    seg_durations.append(d_val)
            except ValueError:
                pass
        elif line.startswith("#EXT-X-BYTERANGE:"):
            has_byterange = True
            br_spec = line.split(":", 1)[1].strip()
            if "@" in br_spec:
                br_len_s, br_off_s = br_spec.split("@", 1)
                br_len, br_off = int(br_len_s), int(br_off_s)
            else:
                br_len, br_off = int(br_spec), last_end_offset
            if br_len <= 0 or br_off < 0 or (file_size is not None and br_off + br_len > file_size):
                raise RuntimeError(f"Cấu trúc EXT-X-BYTERANGE không hợp lệ ({br_off}+{br_len}, file_size={file_size})")
            last_end_offset = br_off + br_len
        elif line == "#EXT-X-ENDLIST":
            has_endlist = True
        elif line == old_media_name:
            line = target_uri
        rewritten.append(line)

    if not (
        rewritten
        and rewritten[0] == "#EXTM3U"
        and has_byterange
        and has_endlist
        and seg_durations
        and (has_map or not require_map)
    ):
        raise RuntimeError(f"Playlist .m3u8 tạo ra không hợp lệ hoặc bị gián đoạn: {m3u8_path}")

    with open(m3u8_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(rewritten) + "\n")

    total_dur = sum(seg_durations)
    return {
        "num_segments": len(seg_durations),
        "max_seg_dur": max(seg_durations),
        "avg_seg_dur": total_dur / len(seg_durations),
        "total_dur": total_dur,
        "target_duration": target_duration,
    }


def verify_mp4_structure(mp4_path: str) -> None:
    """Kiểm tra nhanh cấu trúc MP4/fMP4 bằng ffprobe trước khi ghi đè file gốc."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,width,height",
        "-of", "json", mp4_path,
    ]
    probe = json.loads(subprocess.check_output(cmd, **_win_no_window_kwargs()))
    has_video = any(
        s.get("codec_type") == "video" and int(s.get("width", 0)) > 0 and int(s.get("height", 0)) > 0
        for s in probe.get("streams", [])
    )
    try:
        dur = float(probe.get("format", {}).get("duration", 0) or 0)
    except (TypeError, ValueError):
        dur = 0.0
    if not has_video or dur <= 0:
        raise RuntimeError(f"File MP4/fMP4 xuất ra bị lỗi cấu trúc (has_video={has_video}, duration={dur}): {mp4_path}")


def _build_fallback_reencode_args(
    width: int,
    height: int,
    use_nvenc: bool,
    hls_seg_sec: int,
    gpu_index: int = 0,
    hw_decode_cuda: bool = True,
) -> tuple[list[str], list[str]]:
    """Trả về (hw_decode_args, vcodec_args) nén lại chuẩn H.264 8-bit + IDR keyframe đều cho các file dị."""
    is_high_res = (width * height) > (1920 * 1080)
    if use_nvenc:
        hw_decode = ["-hwaccel", "cuda", "-hwaccel_device", str(gpu_index)] if hw_decode_cuda else []
        maxrate = "25M" if is_high_res else "15M"
        bufsize = "50M" if is_high_res else "30M"
        v_args = [
            "-vf", "format=nv12",
            "-c:v", "h264_nvenc", "-gpu", str(gpu_index), "-preset", "p4", "-rc", "vbr",
            "-cq", "20", "-b:v", "0", "-maxrate", maxrate, "-bufsize", bufsize,
            "-forced-idr", "1", "-force_key_frames", f"expr:gte(t,n_forced*{hls_seg_sec})",
        ]
        return hw_decode, v_args
    return [], [
        "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-force_key_frames", f"expr:gte(t,n_forced*{hls_seg_sec})",
    ]


def _check_segment_anomaly(stats: dict, hls_seg_sec: int, max_segment_reencode_sec: int) -> str | None:
    """Phát hiện video dị: >=30s nhưng chỉ có đúng 1 keyframe/đoạn duy nhất, hoặc vượt ngưỡng user đặt."""
    if stats["num_segments"] == 1 and stats["total_dur"] >= max(30.0, hls_seg_sec * 3):
        return f"video dài {stats['total_dur']:.0f}s nhưng chỉ có 1 keyframe duy nhất"
    if max_segment_reencode_sec > 0 and stats["max_seg_dur"] > max_segment_reencode_sec:
        return f"đoạn dài nhất {stats['max_seg_dur']:.1f}s vượt ngưỡng {max_segment_reencode_sec}s"
    return None


def _strip_all_tags(comment: str) -> str:
    cleaned = comment.replace(SCRAMBLE_TAG, "").replace(LOSSLESS_FMP4_TAG, "")
    return " ".join(cleaned.split())


def _build_comment_tag(existing_comment: str, tag: str | None) -> str:
    cleaned = _strip_all_tags(existing_comment)
    if not tag:
        return cleaned
    return f"{cleaned} {tag}".strip() if cleaned else tag


def _safe_remove(path: str | None):
    if not path:
        return
    for attempt in range(4):
        if not os.path.exists(path):
            return
        try:
            os.remove(path)
            return
        except PermissionError:
            if attempt < 3:
                time.sleep(0.05)
        except OSError:
            return


def _cleanup_temp_stem(directory: str, tmp_stem: str):
    """Dọn sạch mọi file tạm bắt đầu bằng tmp_stem (kể cả file .ts.tmp / .m3u8.tmp nội bộ của FFmpeg)."""
    if not directory or not os.path.isdir(directory):
        return
    try:
        for entry in os.scandir(directory):
            if entry.is_file() and entry.name.startswith(tmp_stem):
                _safe_remove(entry.path)
    except OSError:
        pass


def _ensure_shared_aes_key_file(out_dir: str, key_bytes: bytes, key_filename: str) -> str:
    key_path = os.path.join(out_dir, key_filename)
    with _key_file_lock:
        need_write = True
        if os.path.isfile(key_path):
            try:
                with open(key_path, "rb") as f:
                    if f.read() == key_bytes:
                        need_write = False
            except OSError:
                pass
        if need_write:
            tmp_key = os.path.join(out_dir, f"{TEMP_PREFIX}{os.getpid()}_{uuid.uuid4().hex[:8]}.key")
            try:
                with open(tmp_key, "wb") as f:
                    f.write(key_bytes)
                os.replace(tmp_key, key_path)
            finally:
                _safe_remove(tmp_key)
    return key_path


def _ffmpeg_base_flags(show_stats: bool) -> list[str]:
    flags = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning"]
    if show_stats:
        flags.append("-stats")
    return flags


def _check_not_stopped(stop_event: threading.Event | None):
    if stop_event is not None and stop_event.is_set():
        raise InterruptedError("Đã dừng theo yêu cầu người dùng")


def _process_lossless_fmp4(
    abs_in: str,
    info: dict,
    output_path: str | None,
    restore: bool,
    hls_time: int,
    url_encode_m3u8_uri: bool,
    overwrite: bool,
    use_nvenc: bool,
    gpu_index: int,
    auto_reencode_broken: bool,
    reencode_h264_10bit: bool,
    max_segment_reencode_sec: int,
    test_seconds: int,
    force: bool,
    notices_out: list[str] | None = None,
    stop_event: threading.Event | None = None,
    show_stats: bool = True,
    log_prefix: str = "",
) -> str:
    """Chế độ Lossless Cách 1: -c copy sang fMP4 single-file + .m3u8 (cho rclone crypt / Alist Crypt) hoặc khôi phục về MP4 chuẩn."""
    base_in = os.path.basename(abs_in)
    if not force:
        if not restore:
            if info["is_lossless_fmp4"]:
                _log(f"{log_prefix}[BỎ QUA] Đã đóng gói lossless fMP4 trước đó: {base_in}")
                return "skipped"
            if info["is_scrambled"]:
                _log(f"{log_prefix}[BỎ QUA] File đang ở trạng thái Scramble v6 (tắt LOSSLESS_COPY_MODE nếu muốn khôi phục v6): {base_in}")
                return "skipped"
        else:
            if not info["is_lossless_fmp4"]:
                if info["is_scrambled"]:
                    _log(f"{log_prefix}[BỎ QUA] File là Scramble v6, không phải Lossless fMP4 (đặt LOSSLESS_COPY_MODE=False để khôi phục): {base_in}")
                else:
                    _log(f"{log_prefix}[BỎ QUA] Chưa gắn tag {LOSSLESS_FMP4_TAG} (dùng FORCE_PROCESS=True nếu muốn ép khôi phục): {base_in}")
                return "skipped"

    vcodec_in = (info["video_codec"] or "").lower()
    is_h264_10bit = (vcodec_in == "h264") and info.get("is_10bit", False)
    pre_reencode_reason: str | None = None

    if not restore:
        if vcodec_in not in FMP4_COPY_VIDEO_CODECS:
            if auto_reencode_broken:
                pre_reencode_reason = f"codec '{vcodec_in}' không copy trực tiếp vào fMP4 được"
            else:
                raise ValueError(
                    f"Video codec '{vcodec_in}' không hỗ trợ -c:v copy vào fMP4 "
                    f"(chỉ hỗ trợ {', '.join(sorted(FMP4_COPY_VIDEO_CODECS))}; bật AUTO_REENCODE_BROKEN_LOSSLESS=True để tự chuyển H.264)."
                )
        elif is_h264_10bit and auto_reencode_broken and reencode_h264_10bit:
            pre_reencode_reason = f"H.264 10-bit ({info['pix_fmt']})"
    elif vcodec_in not in FMP4_COPY_VIDEO_CODECS:
        raise ValueError(
            f"Video codec '{vcodec_in}' không hỗ trợ -c:v copy vào MP4 (chỉ hỗ trợ {', '.join(sorted(FMP4_COPY_VIDEO_CODECS))})."
        )

    if overwrite:
        final_mp4 = os.path.splitext(abs_in)[0] + ".mp4"
        if os.path.normcase(abs_in) != os.path.normcase(final_mp4) and os.path.exists(final_mp4):
            raise FileExistsError(
                f"Đã tồn tại file đích {final_mp4} khác với file nguồn {abs_in}, dừng để tránh ghi đè nhầm."
            )
    else:
        if not output_path:
            raise ValueError("Phải cung cấp output_path khi overwrite=False")
        final_mp4 = os.path.abspath(output_path)
        if not final_mp4.lower().endswith(".mp4"):
            final_mp4 = os.path.splitext(final_mp4)[0] + ".mp4"

    final_m3u8 = os.path.splitext(final_mp4)[0] + ".m3u8"
    out_dir = os.path.dirname(final_mp4)
    os.makedirs(out_dir, exist_ok=True)

    tmp_stem = f"{TEMP_PREFIX}{os.getpid()}_{uuid.uuid4().hex[:8]}"
    tmp_mp4_name = f"{tmp_stem}.mp4"
    tmp_mp4 = os.path.join(out_dir, tmp_mp4_name)
    tmp_m3u8 = os.path.join(out_dir, f"{tmp_stem}.m3u8")

    audio_codec = info["audio_codec"]
    if audio_codec == "aac" or (audio_codec == "mp3" and restore):
        acodec = ["-c:a", "copy"]
        audio_note = f"{audio_codec} (copy)"
    elif audio_codec:
        acodec = ["-c:a", "aac", "-b:a", "192k", "-af", "aresample=async=1:first_pts=0"]
        audio_note = f"{audio_codec}->aac"
    else:
        acodec = []
        audio_note = "none"

    vtag = ["-tag:v", "hvc1"] if vcodec_in == "hevc" else []
    limit = ["-t", str(test_seconds)] if test_seconds > 0 else []
    hls_seg_sec = max(1, int(hls_time))
    new_comment = _build_comment_tag(info["comment"], tag=None if restore else LOSSLESS_FMP4_TAG)

    if not restore:
        mux_args = [
            "-f", "hls",
            "-hls_time", str(hls_seg_sec),
            "-hls_playlist_type", "vod",
            "-hls_segment_type", "fmp4",
            "-hls_flags", "single_file+independent_segments",
            "-hls_segment_filename", tmp_mp4,
            tmp_m3u8,
        ]
    else:
        mux_args = ["-movflags", "+faststart", tmp_mp4]

    def build_cmd(reencode: bool, genpts: bool = False, hw_decode_cuda: bool = True) -> list[str]:
        in_flags = ["-fflags", "+genpts+igndts"] if genpts else []
        if reencode:
            hw_decode, v_args = _build_fallback_reencode_args(
                info["width"], info["height"], use_nvenc, hls_seg_sec,
                gpu_index=gpu_index, hw_decode_cuda=hw_decode_cuda,
            )
        else:
            hw_decode, v_args = [], ["-c:v", "copy", *vtag]
        return [
            *_ffmpeg_base_flags(show_stats),
            *in_flags,
            *hw_decode,
            "-i", abs_in,
            *limit,
            "-map", "0:v:0",
            "-map", "0:a:0?",
            *v_args,
            *acodec,
            "-avoid_negative_ts", "make_zero",
            "-metadata", f"comment={new_comment}",
            *mux_args,
        ]

    used_reencode_reason: str | None = None
    stats: dict | None = None
    t0 = time.perf_counter()

    def run_and_validate(reencode: bool, genpts: bool = False) -> dict | None:
        _check_not_stopped(stop_event)
        _cleanup_temp_stem(out_dir, tmp_stem)
        if reencode and use_nvenc:
            try:
                _run_ffmpeg(
                    build_cmd(reencode=True, genpts=genpts, hw_decode_cuda=True),
                    stop_event=stop_event, use_nvenc=True,
                )
            except subprocess.CalledProcessError:
                _log(f"{log_prefix}[CẢNH BÁO] CUDA decode (GPU #{gpu_index}) lỗi với {base_in}, thử lại CPU decode + NVENC GPU #{gpu_index}...")
                _cleanup_temp_stem(out_dir, tmp_stem)
                _run_ffmpeg(
                    build_cmd(reencode=True, genpts=genpts, hw_decode_cuda=False),
                    stop_event=stop_event, use_nvenc=True,
                )
        else:
            _run_ffmpeg(
                build_cmd(reencode=reencode, genpts=genpts, hw_decode_cuda=False),
                stop_event=stop_event, use_nvenc=reencode and use_nvenc,
            )
        _check_not_stopped(stop_event)
        if not os.path.isfile(tmp_mp4) or os.path.getsize(tmp_mp4) == 0:
            raise RuntimeError(f"File xuất ra trống hoặc không tồn tại: {tmp_mp4}")
        verify_mp4_structure(tmp_mp4)
        if not restore:
            return rewrite_m3u8_playlist(
                tmp_m3u8,
                old_media_name=tmp_mp4_name,
                new_media_name=os.path.basename(final_mp4),
                media_file_path=tmp_mp4,
                url_encode=url_encode_m3u8_uri,
                require_map=True,
            )
        return None

    try:
        if pre_reencode_reason:
            used_reencode_reason = pre_reencode_reason
            _log(f"{log_prefix}[TỰ SỬA] {base_in}: {pre_reencode_reason} -> tự nén lại H.264 chuẩn (keyframe {hls_seg_sec}s)...")
            stats = run_and_validate(reencode=True)
        else:
            copy_err: Exception | None = None
            try:
                stats = run_and_validate(reencode=False, genpts=False)
            except (subprocess.CalledProcessError, RuntimeError) as exc1:
                _check_not_stopped(stop_event)
                _log(f"{log_prefix}[CẢNH BÁO] {base_in}: -c copy lần 1 gặp lỗi timestamp/cấu trúc ({exc1}), thử lại lossless với +genpts...")
                try:
                    stats = run_and_validate(reencode=False, genpts=True)
                except (subprocess.CalledProcessError, RuntimeError) as exc2:
                    copy_err = exc2

            if copy_err is not None:
                if not restore and auto_reencode_broken:
                    used_reencode_reason = f"remux -c copy lỗi cấu trúc/timestamp ({copy_err})"
                    _log(f"{log_prefix}[TỰ SỬA] {base_in}: {used_reencode_reason} -> tự nén lại H.264 chuẩn...")
                    stats = run_and_validate(reencode=True)
                else:
                    raise copy_err

            if not restore and stats is not None:
                anomaly = _check_segment_anomaly(stats, hls_seg_sec, max_segment_reencode_sec)
                if anomaly:
                    if auto_reencode_broken:
                        used_reencode_reason = anomaly
                        _log(f"{log_prefix}[TỰ SỬA] {base_in}: {anomaly} -> tự nén lại H.264 chuẩn (keyframe {hls_seg_sec}s)...")
                        stats = run_and_validate(reencode=True)
                    else:
                        msg = f"Cảnh báo keyframe: {anomaly} (giữ nguyên -c copy vì AUTO_REENCODE_BROKEN_LOSSLESS=False)"
                        _log(f"{log_prefix}[CẢNH BÁO] {base_in}: {msg}")
                        if notices_out is not None:
                            notices_out.append(f"{os.path.basename(final_mp4)}: {msg}")

        _check_not_stopped(stop_event)
        os.replace(tmp_mp4, final_mp4)
        if not restore:
            os.replace(tmp_m3u8, final_m3u8)

        if overwrite and os.path.normcase(abs_in) != os.path.normcase(final_mp4):
            _safe_remove(abs_in)
        if restore and overwrite and os.path.exists(final_m3u8):
            _safe_remove(final_m3u8)
    finally:
        _cleanup_temp_stem(out_dir, tmp_stem)

    elapsed = time.perf_counter() - t0
    if not restore:
        seg_info = f"{stats['num_segments']} đoạn, dài nhất {stats['max_seg_dur']:.1f}s" if stats else ""
        if used_reencode_reason:
            enc_lbl = f"NVENC GPU #{gpu_index}" if use_nvenc else "x264"
            v_note = f"re-encode H.264 ({enc_lbl}) vì {used_reencode_reason}"
            if notices_out is not None:
                notices_out.append(f"{os.path.basename(final_mp4)}: đã tự re-encode ({used_reencode_reason})")
        else:
            v_note = f"{vcodec_in} copy 100%"
            if stats and stats["max_seg_dur"] > 30.0:
                msg = f"keyframe gốc hơi thưa (đoạn dài nhất {stats['max_seg_dur']:.1f}s, đã tự co giãn -c copy)"
                _log(f"{log_prefix}[LƯU Ý] {os.path.basename(final_mp4)}: {msg}")
                if notices_out is not None:
                    notices_out.append(f"{os.path.basename(final_mp4)}: {msg}")
            if is_h264_10bit:
                msg = f"H.264 10-bit ({info['pix_fmt']}) - app WebDAV (Infuse/mpv/VLC) xem tốt, trình duyệt web hls.js có thể không giải mã"
                _log(f"{log_prefix}[LƯU Ý] {os.path.basename(final_mp4)}: {msg}")
                if notices_out is not None:
                    notices_out.append(f"{os.path.basename(final_mp4)}: {msg}")
        _log(
            f"{log_prefix}[LOSSLESS fMP4 XONG - {elapsed:.1f}s] {os.path.basename(final_mp4)} + {os.path.basename(final_m3u8)} "
            f"({seg_info} | video: {v_note}, audio: {audio_note})"
        )
    else:
        _log(
            f"{log_prefix}[KHÔI PHỤC LOSSLESS XONG - {elapsed:.1f}s] {os.path.basename(final_mp4)} "
            f"(MP4 +faststart, video: {vcodec_in} copy 100%, audio: {audio_note})"
        )
    return "processed"


def _process_lossless_aes128(
    abs_in: str,
    aes_m3u8_existing: str | None,
    output_path: str | None,
    passphrase: str,
    restore: bool,
    hls_time: int,
    url_encode_m3u8_uri: bool,
    aes_key_filename: str,
    aes_key_uri: str,
    overwrite: bool,
    use_nvenc: bool,
    gpu_index: int,
    auto_reencode_broken: bool,
    reencode_h264_10bit: bool,
    max_segment_reencode_sec: int,
    test_seconds: int,
    force: bool,
    notices_out: list[str] | None = None,
    stop_event: threading.Event | None = None,
    show_stats: bool = True,
    log_prefix: str = "",
) -> str:
    """Chế độ Lossless Cách 2: -c copy mã hóa HLS AES-128 single-file byte-range (.ts + .m3u8) và giải mã bit-exact về .mp4."""
    base_in = os.path.basename(abs_in)
    key_bytes = derive_aes128_key(passphrase)

    if restore:
        if abs_in.lower().endswith(".m3u8"):
            m3u8_in = abs_in
            ts_in = os.path.splitext(abs_in)[0] + ".ts"
            if not os.path.isfile(ts_in):
                raise FileNotFoundError(f"Không tìm thấy file .ts tương ứng với playlist: {ts_in}")
        else:
            ts_in = abs_in
            m3u8_in = aes_m3u8_existing

        if not m3u8_in:
            if not force:
                _log(f"{log_prefix}[BỎ QUA] Không phải file mã hóa HLS AES-128 (.ts + .m3u8): {base_in}")
                return "skipped"
            raise FileNotFoundError(f"Không tìm thấy playlist .m3u8 có #EXT-X-KEY:METHOD=AES-128 cho: {abs_in}")

        if overwrite:
            final_mp4 = os.path.splitext(ts_in)[0] + ".mp4"
            if os.path.exists(final_mp4):
                raise FileExistsError(f"Đã tồn tại file đích {final_mp4}, dừng để tránh ghi đè nhầm.")
        else:
            if not output_path:
                raise ValueError("Phải cung cấp output_path khi overwrite=False")
            final_mp4 = os.path.abspath(output_path)
            if not final_mp4.lower().endswith(".mp4"):
                final_mp4 = os.path.splitext(final_mp4)[0] + ".mp4"

        out_dir = os.path.dirname(final_mp4)
        ts_dir = os.path.dirname(ts_in)
        os.makedirs(out_dir, exist_ok=True)

        tmp_stem = f"{TEMP_PREFIX}{os.getpid()}_{uuid.uuid4().hex[:8]}"
        tmp_mp4 = os.path.join(out_dir, f"{tmp_stem}.mp4")
        tmp_key = os.path.join(ts_dir, f"{tmp_stem}.key")
        tmp_dec_m3u8 = os.path.join(ts_dir, f"{tmp_stem}_dec.m3u8")
        tmp_ts_link = os.path.join(ts_dir, f"{tmp_stem}_src.ts")

        t0 = time.perf_counter()
        try:
            _check_not_stopped(stop_event)
            with open(tmp_key, "wb") as f:
                f.write(key_bytes)

            try:
                os.link(ts_in, tmp_ts_link)
                seg_ref = os.path.basename(tmp_ts_link)
            except OSError:
                tmp_ts_link = None
                seg_ref = os.path.basename(ts_in)

            with open(m3u8_in, "r", encoding="utf-8") as f:
                orig_lines = f.read().splitlines()

            dec_lines = []
            for ln in orig_lines:
                if ln.startswith("#EXT-X-KEY:"):
                    ln = re.sub(r'URI="[^"]*"', f'URI="{os.path.basename(tmp_key)}"', ln)
                elif ln and not ln.startswith("#"):
                    ln = seg_ref
                dec_lines.append(ln)

            with open(tmp_dec_m3u8, "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(dec_lines) + "\n")

            cmd = [
                *_ffmpeg_base_flags(show_stats),
                "-allowed_extensions", "ALL",
                "-i", tmp_dec_m3u8,
                "-map", "0:v:0",
                "-map", "0:a:0?",
                "-c:v", "copy",
                "-c:a", "copy",
                "-avoid_negative_ts", "make_zero",
                "-movflags", "+faststart",
                tmp_mp4,
            ]
            try:
                _run_ffmpeg(cmd, cwd=ts_dir, stop_event=stop_event, use_nvenc=False)
            except subprocess.CalledProcessError as exc:
                raise RuntimeError(
                    f"Giải mã AES-128 thất bại cho {os.path.basename(ts_in)} — hãy kiểm tra lại PASSPHRASE!"
                ) from exc

            _check_not_stopped(stop_event)
            if not os.path.isfile(tmp_mp4) or os.path.getsize(tmp_mp4) == 0:
                raise RuntimeError(f"File khôi phục trống hoặc không tồn tại: {tmp_mp4}")
            verify_mp4_structure(tmp_mp4)

            os.replace(tmp_mp4, final_mp4)
            if overwrite:
                _safe_remove(ts_in)
                _safe_remove(m3u8_in)
        finally:
            _cleanup_temp_stem(out_dir, tmp_stem)
            if os.path.normcase(ts_dir) != os.path.normcase(out_dir):
                _cleanup_temp_stem(ts_dir, tmp_stem)

        elapsed = time.perf_counter() - t0
        _log(
            f"{log_prefix}[GIẢI MÃ AES-128 XONG - {elapsed:.1f}s] {os.path.basename(final_mp4)} "
            f"(MP4 +faststart, copy bit-by-bit 100%)"
        )
        return "processed"

    # === MÃ HÓA HLS AES-128 SINGLE-FILE BYTE-RANGE (.ts + .m3u8) ===
    if aes_m3u8_existing and not force:
        _log(f"{log_prefix}[BỎ QUA] Đã mã hóa HLS AES-128 trước đó: {base_in}")
        return "skipped"

    info = get_media_info(abs_in)
    if not force:
        if info["is_scrambled"]:
            _log(f"{log_prefix}[BỎ QUA] File đang ở trạng thái Scramble v6 (tắt LOSSLESS_COPY_MODE nếu muốn khôi phục v6): {base_in}")
            return "skipped"
        if info["is_lossless_fmp4"]:
            _log(f"{log_prefix}[BỎ QUA] File đang ở trạng thái Lossless fMP4 (đặt LOSSLESS_AES128=False & RESTORE_MODE=True nếu muốn khôi phục): {base_in}")
            return "skipped"

    vcodec_in = (info["video_codec"] or "").lower()
    is_h264_10bit = (vcodec_in == "h264") and info.get("is_10bit", False)
    pre_reencode_reason: str | None = None
    if vcodec_in not in TS_COPY_VIDEO_CODECS:
        if auto_reencode_broken:
            pre_reencode_reason = f"codec '{vcodec_in}' không copy trực tiếp vào HLS MPEG-TS được"
        else:
            raise ValueError(
                f"Video codec '{vcodec_in}' không hỗ trợ -c:v copy vào HLS MPEG-TS AES-128 "
                f"(chỉ hỗ trợ {', '.join(sorted(TS_COPY_VIDEO_CODECS))}; bật AUTO_REENCODE_BROKEN_LOSSLESS=True để tự chuyển H.264)."
            )
    elif is_h264_10bit and auto_reencode_broken and reencode_h264_10bit:
        pre_reencode_reason = f"H.264 10-bit ({info['pix_fmt']})"

    if overwrite:
        final_ts = os.path.splitext(abs_in)[0] + ".ts"
        if os.path.normcase(abs_in) != os.path.normcase(final_ts) and os.path.exists(final_ts):
            raise FileExistsError(
                f"Đã tồn tại file đích {final_ts} khác với file nguồn {abs_in}, dừng để tránh ghi đè nhầm."
            )
    else:
        if not output_path:
            raise ValueError("Phải cung cấp output_path khi overwrite=False")
        final_ts = os.path.splitext(os.path.abspath(output_path))[0] + ".ts"

    final_m3u8 = os.path.splitext(final_ts)[0] + ".m3u8"
    out_dir = os.path.dirname(final_ts)
    os.makedirs(out_dir, exist_ok=True)

    audio_codec = info["audio_codec"]
    if audio_codec == "aac":
        acodec = ["-c:a", "copy"]
        audio_note = "aac (copy)"
    elif audio_codec:
        acodec = ["-c:a", "aac", "-b:a", "192k", "-af", "aresample=async=1:first_pts=0"]
        audio_note = f"{audio_codec}->aac"
    else:
        acodec = []
        audio_note = "none"

    tmp_stem = f"{TEMP_PREFIX}{os.getpid()}_{uuid.uuid4().hex[:8]}"
    tmp_ts_name = f"{tmp_stem}.ts"
    tmp_ts = os.path.join(out_dir, tmp_ts_name)
    tmp_m3u8 = os.path.join(out_dir, f"{tmp_stem}.m3u8")

    hls_seg_sec = max(1, int(hls_time))
    limit = ["-t", str(test_seconds)] if test_seconds > 0 else []
    key_uri_effective = aes_key_uri.strip() or (
        urllib.parse.quote(aes_key_filename, safe=".-_~") if url_encode_m3u8_uri else aes_key_filename
    )
    iv_hex = os.urandom(16).hex()

    used_reencode_reason: str | None = None
    stats: dict | None = None
    t0 = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            tmp_key_path = os.path.join(tmpdir, "enc.key")
            tmp_keyinfo_path = os.path.join(tmpdir, "enc.keyinfo")
            with open(tmp_key_path, "wb") as f:
                f.write(key_bytes)
            with open(tmp_keyinfo_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(f"{key_uri_effective}\n{tmp_key_path}\n{iv_hex}\n")

            def build_aes_cmd(reencode: bool, genpts: bool = False, hw_decode_cuda: bool = True) -> list[str]:
                in_flags = ["-fflags", "+genpts+igndts"] if genpts else []
                if reencode:
                    hw_decode, v_args = _build_fallback_reencode_args(
                        info["width"], info["height"], use_nvenc, hls_seg_sec,
                        gpu_index=gpu_index, hw_decode_cuda=hw_decode_cuda,
                    )
                else:
                    hw_decode, v_args = [], ["-c:v", "copy"]
                return [
                    *_ffmpeg_base_flags(show_stats),
                    *in_flags,
                    *hw_decode,
                    "-i", abs_in,
                    *limit,
                    "-map", "0:v:0",
                    "-map", "0:a:0?",
                    *v_args,
                    *acodec,
                    "-avoid_negative_ts", "make_zero",
                    "-f", "hls",
                    "-hls_time", str(hls_seg_sec),
                    "-hls_playlist_type", "vod",
                    "-hls_segment_type", "mpegts",
                    "-hls_flags", "single_file+independent_segments",
                    "-hls_key_info_file", tmp_keyinfo_path,
                    "-hls_segment_filename", tmp_ts,
                    tmp_m3u8,
                ]

            def run_aes_and_validate(reencode: bool, genpts: bool = False) -> dict:
                _check_not_stopped(stop_event)
                _cleanup_temp_stem(out_dir, tmp_stem)
                if reencode and use_nvenc:
                    try:
                        _run_ffmpeg(
                            build_aes_cmd(reencode=True, genpts=genpts, hw_decode_cuda=True),
                            cwd=tmpdir, stop_event=stop_event, use_nvenc=True,
                        )
                    except subprocess.CalledProcessError:
                        _log(f"{log_prefix}[CẢNH BÁO] CUDA decode (GPU #{gpu_index}) lỗi với {base_in}, thử lại CPU decode + NVENC GPU #{gpu_index}...")
                        _cleanup_temp_stem(out_dir, tmp_stem)
                        _run_ffmpeg(
                            build_aes_cmd(reencode=True, genpts=genpts, hw_decode_cuda=False),
                            cwd=tmpdir, stop_event=stop_event, use_nvenc=True,
                        )
                else:
                    _run_ffmpeg(
                        build_aes_cmd(reencode=reencode, genpts=genpts, hw_decode_cuda=False),
                        cwd=tmpdir, stop_event=stop_event, use_nvenc=reencode and use_nvenc,
                    )
                _check_not_stopped(stop_event)
                if not os.path.isfile(tmp_ts) or os.path.getsize(tmp_ts) == 0:
                    raise RuntimeError(f"File mã hóa trống hoặc không tồn tại: {tmp_ts}")
                return rewrite_m3u8_playlist(
                    tmp_m3u8,
                    old_media_name=tmp_ts_name,
                    new_media_name=os.path.basename(final_ts),
                    media_file_path=tmp_ts,
                    url_encode=url_encode_m3u8_uri,
                    require_map=False,
                )

            if pre_reencode_reason:
                used_reencode_reason = pre_reencode_reason
                _log(f"{log_prefix}[TỰ SỬA] {base_in}: {pre_reencode_reason} -> tự nén lại H.264 chuẩn (keyframe {hls_seg_sec}s)...")
                stats = run_aes_and_validate(reencode=True)
            else:
                copy_err: Exception | None = None
                try:
                    stats = run_aes_and_validate(reencode=False, genpts=False)
                except (subprocess.CalledProcessError, RuntimeError) as exc1:
                    _check_not_stopped(stop_event)
                    _log(f"{log_prefix}[CẢNH BÁO] {base_in}: -c copy lần 1 gặp lỗi timestamp/cấu trúc ({exc1}), thử lại lossless với +genpts...")
                    try:
                        stats = run_aes_and_validate(reencode=False, genpts=True)
                    except (subprocess.CalledProcessError, RuntimeError) as exc2:
                        copy_err = exc2

                if copy_err is not None:
                    if auto_reencode_broken:
                        used_reencode_reason = f"remux -c copy lỗi cấu trúc/timestamp ({copy_err})"
                        _log(f"{log_prefix}[TỰ SỬA] {base_in}: {used_reencode_reason} -> tự nén lại H.264 chuẩn...")
                        stats = run_aes_and_validate(reencode=True)
                    else:
                        raise copy_err

                anomaly = _check_segment_anomaly(stats, hls_seg_sec, max_segment_reencode_sec)
                if anomaly:
                    if auto_reencode_broken:
                        used_reencode_reason = anomaly
                        _log(f"{log_prefix}[TỰ SỬA] {base_in}: {anomaly} -> tự nén lại H.264 chuẩn (keyframe {hls_seg_sec}s)...")
                        stats = run_aes_and_validate(reencode=True)
                    else:
                        msg = f"Cảnh báo keyframe: {anomaly} (giữ nguyên -c copy vì AUTO_REENCODE_BROKEN_LOSSLESS=False)"
                        _log(f"{log_prefix}[CẢNH BÁO] {base_in}: {msg}")
                        if notices_out is not None:
                            notices_out.append(f"{os.path.basename(final_ts)}: {msg}")

        _check_not_stopped(stop_event)
        _ensure_shared_aes_key_file(out_dir, key_bytes, aes_key_filename)

        os.replace(tmp_ts, final_ts)
        os.replace(tmp_m3u8, final_m3u8)

        if overwrite and os.path.normcase(abs_in) != os.path.normcase(final_ts):
            _safe_remove(abs_in)
    finally:
        _cleanup_temp_stem(out_dir, tmp_stem)

    elapsed = time.perf_counter() - t0
    seg_info = f"{stats['num_segments']} đoạn, dài nhất {stats['max_seg_dur']:.1f}s" if stats else ""
    if used_reencode_reason:
        enc_lbl = f"NVENC GPU #{gpu_index}" if use_nvenc else "x264"
        v_note = f"re-encode H.264 ({enc_lbl}) vì {used_reencode_reason}"
        if notices_out is not None:
            notices_out.append(f"{os.path.basename(final_ts)}: đã tự re-encode ({used_reencode_reason})")
    else:
        v_note = f"{vcodec_in} copy 100%"
        if stats and stats["max_seg_dur"] > 30.0:
            msg = f"keyframe gốc hơi thưa (đoạn dài nhất {stats['max_seg_dur']:.1f}s, đã tự co giãn -c copy)"
            _log(f"{log_prefix}[LƯU Ý] {os.path.basename(final_ts)}: {msg}")
            if notices_out is not None:
                notices_out.append(f"{os.path.basename(final_ts)}: {msg}")
        if is_h264_10bit:
            msg = f"H.264 10-bit ({info['pix_fmt']}) - app WebDAV (Infuse/mpv/VLC) xem tốt, trình duyệt web hls.js có thể không giải mã"
            _log(f"{log_prefix}[LƯU Ý] {os.path.basename(final_ts)}: {msg}")
            if notices_out is not None:
                notices_out.append(f"{os.path.basename(final_ts)}: {msg}")
    _log(
        f"{log_prefix}[AES-128 LOSSLESS XONG - {elapsed:.1f}s] {os.path.basename(final_ts)} + {os.path.basename(final_m3u8)} "
        f"({seg_info} | video: {v_note}, audio: {audio_note}, key URI: {key_uri_effective})"
    )
    return "processed"


def process_video(
    input_path: str,
    output_path: str | None = None,
    passphrase: str = PASSPHRASE,
    restore: bool = False,
    lossless_copy: bool = False,
    lossless_aes128: bool = True,
    create_m3u8: bool = True,
    hls_time: int = 4,
    url_encode_m3u8_uri: bool = True,
    aes_key_filename: str = AES_KEY_FILENAME,
    aes_key_uri: str = AES_KEY_URI,
    overwrite: bool = False,
    use_nvenc: bool = True,
    gpu_index: int = 0,
    auto_reencode_broken: bool = AUTO_REENCODE_BROKEN_LOSSLESS,
    reencode_h264_10bit: bool = REENCODE_H264_10BIT,
    max_segment_reencode_sec: int = MAX_SEGMENT_REENCODE_SEC,
    test_seconds: int = 0,
    force: bool = False,
    notices_out: list[str] | None = None,
    stop_event: threading.Event | None = None,
    show_stats: bool = True,
    log_prefix: str = "",
) -> str:
    """Xử lý 1 file video theo chế độ đã chọn (Visual Scramble v6 hoặc Lossless -c copy). Trả về 'processed' hoặc 'skipped'."""
    if test_seconds > 0 and overwrite:
        raise ValueError(
            "CẢNH BÁO AN TOÀN: Không được bật OVERWRITE_ORIGINAL=True khi TEST_SECONDS > 0 "
            "(sẽ ghi đè làm mất phần còn lại của video gốc)."
        )

    _check_not_stopped(stop_event)
    abs_in = os.path.abspath(input_path)
    if not os.path.isfile(abs_in):
        raise FileNotFoundError(f"Không tìm thấy file video: {abs_in}")

    resolved_gpu = max(0, int(gpu_index))
    aes_m3u8_existing = detect_aes128_playlist(abs_in)
    base_in = os.path.basename(abs_in)

    # Nhánh 1: Chế độ Lossless bit-by-bit (-c copy)
    if lossless_copy:
        if lossless_aes128:
            return _process_lossless_aes128(
                abs_in=abs_in,
                aes_m3u8_existing=aes_m3u8_existing,
                output_path=output_path,
                passphrase=passphrase,
                restore=restore,
                hls_time=hls_time,
                url_encode_m3u8_uri=url_encode_m3u8_uri,
                aes_key_filename=aes_key_filename,
                aes_key_uri=aes_key_uri,
                overwrite=overwrite,
                use_nvenc=use_nvenc,
                gpu_index=resolved_gpu,
                auto_reencode_broken=auto_reencode_broken,
                reencode_h264_10bit=reencode_h264_10bit,
                max_segment_reencode_sec=max_segment_reencode_sec,
                test_seconds=test_seconds,
                force=force,
                notices_out=notices_out,
                stop_event=stop_event,
                show_stats=show_stats,
                log_prefix=log_prefix,
            )
        if aes_m3u8_existing:
            _log(
                f"{log_prefix}[BỎ QUA] File đang mã hóa HLS AES-128 (đặt LOSSLESS_AES128=True để khôi phục): "
                f"{base_in}"
            )
            return "skipped"
        info = get_media_info(abs_in)
        return _process_lossless_fmp4(
            abs_in=abs_in,
            info=info,
            output_path=output_path,
            restore=restore,
            hls_time=hls_time,
            url_encode_m3u8_uri=url_encode_m3u8_uri,
            overwrite=overwrite,
            use_nvenc=use_nvenc,
            gpu_index=resolved_gpu,
            auto_reencode_broken=auto_reencode_broken,
            reencode_h264_10bit=reencode_h264_10bit,
            max_segment_reencode_sec=max_segment_reencode_sec,
            test_seconds=test_seconds,
            force=force,
            notices_out=notices_out,
            stop_event=stop_event,
            show_stats=show_stats,
            log_prefix=log_prefix,
        )

    # Nhánh 2: Chế độ Scramble hình ảnh v6 (20x15 + lật ô + đảo màu — xem được trên web drive.google.com + Tampermonkey)
    if aes_m3u8_existing:
        _log(
            f"{log_prefix}[BỎ QUA] File đang mã hóa HLS AES-128 (bật LOSSLESS_COPY_MODE=True & LOSSLESS_AES128=True để khôi phục): "
            f"{base_in}"
        )
        return "skipped"

    info = get_media_info(abs_in)
    w, h, audio_codec = info["width"], info["height"], info["audio_codec"]
    if w <= 0 or h <= 0:
        raise RuntimeError(f"Không đọc được luồng video hợp lệ: {abs_in}")

    if not force:
        if not restore:
            if info["is_scrambled"]:
                _log(f"{log_prefix}[BỎ QUA] Đã scramble v6 trước đó (có tag {SCRAMBLE_TAG}): {base_in}")
                return "skipped"
            if info["is_lossless_fmp4"]:
                _log(f"{log_prefix}[BỎ QUA] File đang ở trạng thái Lossless fMP4 ({LOSSLESS_FMP4_TAG}): {base_in}")
                return "skipped"
        else:
            if not info["is_scrambled"]:
                if info["is_lossless_fmp4"]:
                    _log(
                        f"{log_prefix}[BỎ QUA] File là Lossless fMP4, không phải Scramble v6 "
                        f"(bật LOSSLESS_COPY_MODE=True & LOSSLESS_AES128=False để khôi phục): {base_in}"
                    )
                else:
                    _log(
                        f"{log_prefix}[BỎ QUA] Chưa gắn tag scramble v6 (dùng FORCE_PROCESS=True nếu muốn ép khôi phục): "
                        f"{base_in}"
                    )
                return "skipped"

    tw = (w // COLS) & ~1
    th = (h // ROWS) & ~1
    if tw < 2 or th < 2:
        raise ValueError(f"Độ phân giải video quá nhỏ ({w}x{h}) so với lưới {COLS}x{ROWS}")
    out_w, out_h = tw * COLS, th * ROWS

    if overwrite:
        final_mp4 = os.path.splitext(abs_in)[0] + ".mp4"
        if os.path.normcase(abs_in) != os.path.normcase(final_mp4) and os.path.exists(final_mp4):
            raise FileExistsError(
                f"Đã tồn tại file đích {final_mp4} khác với file nguồn {abs_in}, dừng để tránh ghi đè nhầm."
            )
    else:
        if not output_path:
            raise ValueError("Phải cung cấp output_path khi overwrite=False")
        final_mp4 = os.path.abspath(output_path)
        if not final_mp4.lower().endswith(".mp4"):
            final_mp4 = os.path.splitext(final_mp4)[0] + ".mp4"

    emit_hls = create_m3u8 and (not restore)
    final_m3u8 = os.path.splitext(final_mp4)[0] + ".m3u8"
    out_dir = os.path.dirname(final_mp4)
    os.makedirs(out_dir, exist_ok=True)

    tmp_stem = f"{TEMP_PREFIX}{os.getpid()}_{uuid.uuid4().hex[:8]}"
    tmp_mp4_name = f"{tmp_stem}.mp4"
    tmp_mp4 = os.path.join(out_dir, tmp_mp4_name)
    tmp_m3u8 = os.path.join(out_dir, f"{tmp_stem}.m3u8")

    perm, flags = build_scramble_maps(passphrase, COLS * ROWS, inverse=restore)
    new_comment = _build_comment_tag(info["comment"], tag=None if restore else SCRAMBLE_TAG)
    hls_seg_sec = max(1, int(hls_time))
    is_high_res = (out_w * out_h) > (1920 * 1080)

    def build_ffmpeg_cmd(shader_name: str, hw_decode_cuda: bool) -> list[str]:
        crop_prefix = f"crop={out_w}:{out_h}:0:0," if (out_w != w or out_h != h) else ""
        out_fmt = "nv12" if use_nvenc else "yuv420p"
        # Không ép Vulkan vào card TCC: để libplacebo tự chọn thiết bị Vulkan WDDM sẵn có của hệ thống
        vf = f"{crop_prefix}libplacebo=format={out_fmt}:custom_shader_path={shader_name}"

        hw_decode = (
            ["-hwaccel", "cuda", "-hwaccel_device", str(resolved_gpu)]
            if (use_nvenc and hw_decode_cuda) else []
        )

        if use_nvenc:
            if restore:
                vcodec = [
                    "-c:v", "h264_nvenc", "-gpu", str(resolved_gpu), "-preset", "p4", "-rc", "vbr",
                    "-cq", "19", "-b:v", "0", "-maxrate", "25M", "-bufsize", "50M",
                ]
            else:
                maxrate = "20M" if is_high_res else "10M"
                bufsize = "40M" if is_high_res else "20M"
                vcodec = [
                    "-c:v", "h264_nvenc", "-gpu", str(resolved_gpu), "-preset", "p4", "-rc", "vbr",
                    "-cq", "22", "-b:v", "0", "-maxrate", maxrate, "-bufsize", bufsize,
                ]
            if emit_hls:
                vcodec += ["-forced-idr", "1", "-force_key_frames", f"expr:gte(t,n_forced*{hls_seg_sec})"]
        else:
            crf = "18" if restore else "20"
            vcodec = ["-c:v", "libx264", "-preset", "fast", "-crf", crf, "-pix_fmt", "yuv420p"]
            if emit_hls:
                vcodec += ["-force_key_frames", f"expr:gte(t,n_forced*{hls_seg_sec})"]

        if audio_codec == "aac" or (audio_codec == "mp3" and not emit_hls):
            acodec = ["-c:a", "copy"]
        elif audio_codec:
            acodec = ["-c:a", "aac", "-b:a", "192k", "-af", "aresample=async=1:first_pts=0"]
        else:
            acodec = []

        limit = ["-t", str(test_seconds)] if test_seconds > 0 else []

        if emit_hls:
            mux_args = [
                "-f", "hls",
                "-hls_time", str(hls_seg_sec),
                "-hls_playlist_type", "vod",
                "-hls_segment_type", "fmp4",
                "-hls_flags", "single_file+independent_segments",
                "-hls_segment_filename", tmp_mp4,
                tmp_m3u8,
            ]
        else:
            mux_args = ["-movflags", "+faststart", tmp_mp4]

        return [
            *_ffmpeg_base_flags(show_stats),
            *hw_decode,
            "-i", abs_in,
            *limit,
            "-vf", vf,
            "-map", "0:v:0",
            "-map", "0:a:0?",
            *vcodec,
            *acodec,
            "-avoid_negative_ts", "make_zero",
            "-metadata", f"comment={new_comment}",
            *mux_args,
        ]

    t0 = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            shader_name = "unscramble.glsl" if restore else "scramble.glsl"
            write_scramble_shader(
                os.path.join(tmpdir, shader_name), COLS, ROWS, perm, flags, inverse=restore
            )

            cmd = build_ffmpeg_cmd(shader_name, hw_decode_cuda=use_nvenc)
            try:
                _run_ffmpeg(cmd, cwd=tmpdir, stop_event=stop_event, use_nvenc=use_nvenc)
            except subprocess.CalledProcessError:
                if not use_nvenc:
                    raise
                _log(f"{log_prefix}[CẢNH BÁO] CUDA decode (GPU #{resolved_gpu}) lỗi với {base_in}, thử lại bằng CPU decode + NVENC GPU #{resolved_gpu}...")
                _cleanup_temp_stem(out_dir, tmp_stem)
                cmd_fallback = build_ffmpeg_cmd(shader_name, hw_decode_cuda=False)
                _run_ffmpeg(cmd_fallback, cwd=tmpdir, stop_event=stop_event, use_nvenc=True)

        _check_not_stopped(stop_event)
        if not os.path.isfile(tmp_mp4) or os.path.getsize(tmp_mp4) == 0:
            raise RuntimeError(f"File xuất ra trống hoặc không tồn tại: {tmp_mp4}")
        verify_mp4_structure(tmp_mp4)

        if emit_hls:
            rewrite_m3u8_playlist(
                tmp_m3u8,
                old_media_name=tmp_mp4_name,
                new_media_name=os.path.basename(final_mp4),
                media_file_path=tmp_mp4,
                url_encode=url_encode_m3u8_uri,
                require_map=True,
            )

        _check_not_stopped(stop_event)
        os.replace(tmp_mp4, final_mp4)
        if emit_hls:
            os.replace(tmp_m3u8, final_m3u8)

        if overwrite and os.path.normcase(abs_in) != os.path.normcase(final_mp4):
            _safe_remove(abs_in)
        if restore and overwrite and os.path.exists(final_m3u8):
            _safe_remove(final_m3u8)
    finally:
        _cleanup_temp_stem(out_dir, tmp_stem)

    elapsed = time.perf_counter() - t0
    action = "KHÔI PHỤC v6" if restore else "SCRAMBLE v6"
    hls_note = f" + {os.path.basename(final_m3u8)} (fMP4 {hls_seg_sec}s)" if emit_hls else " (MP4 +faststart)"
    gpu_note = f"GPU #{resolved_gpu}" if use_nvenc else "CPU"
    if not audio_codec:
        audio_note = "none"
    elif audio_codec == "aac" or (audio_codec == "mp3" and not emit_hls):
        audio_note = f"{audio_codec} (copy)"
    else:
        audio_note = f"{audio_codec}->aac"
    _log(
        f"{log_prefix}[{action} XONG - {elapsed:.1f}s] {os.path.basename(final_mp4)}{hls_note} "
        f"({out_w}x{out_h}, lưới {COLS}x{ROWS}, ô {tw}x{th}, {gpu_note}, audio: {audio_note})"
    )
    return "processed"


def scramble_video(
    input_path: str,
    output_path: str,
    passphrase: str,
    use_nvenc: bool = True,
    gpu_index: int = GPU_INDEX,
    test_seconds: int = 0,
    create_m3u8: bool = True,
    hls_time: int = 4,
    restore: bool = False,
    lossless_copy: bool = False,
    lossless_aes128: bool = True,
):
    """Hàm tương thích ngược để chạy lẻ 1 file video."""
    resolved_gpu, _ = select_gpu(gpu_index, use_nvenc=use_nvenc, interactive=True)
    return process_video(
        input_path=input_path,
        output_path=output_path,
        passphrase=passphrase,
        restore=restore,
        lossless_copy=lossless_copy,
        lossless_aes128=lossless_aes128,
        create_m3u8=create_m3u8,
        hls_time=hls_time,
        url_encode_m3u8_uri=URL_ENCODE_M3U8_URI,
        aes_key_filename=AES_KEY_FILENAME,
        aes_key_uri=AES_KEY_URI,
        overwrite=False,
        use_nvenc=use_nvenc,
        gpu_index=resolved_gpu,
        test_seconds=test_seconds,
        force=FORCE_PROCESS,
    )


def find_videos_same_dir(target_dir: str) -> list[str]:
    videos = []
    for entry in os.scandir(target_dir):
        if not entry.is_file():
            continue
        name = entry.name
        if name.startswith(TEMP_PREFIX):
            continue
        ext = os.path.splitext(name)[1].lower()
        if ext in VIDEO_EXTENSIONS:
            videos.append(entry.path)
    videos.sort(key=lambda p: os.path.basename(p).lower())
    return videos


def _describe_mode(restore: bool, lossless_copy: bool, lossless_aes128: bool) -> str:
    if lossless_copy:
        if lossless_aes128:
            return "KHÔI PHỤC LOSSLESS HLS AES-128 (-c copy)" if restore else "MÃ HÓA LOSSLESS HLS AES-128 (.ts + .m3u8, -c copy)"
        return "KHÔI PHỤC LOSSLESS fMP4 (-c copy)" if restore else "ĐÓNG GÓI LOSSLESS fMP4 (.mp4 + .m3u8, -c copy cho rclone crypt)"
    return "KHÔI PHỤC SCRAMBLE v6 (20x15)" if restore else "MÃ HÓA SCRAMBLE HÌNH ẢNH v6 (20x15)"


def _dry_run_inspect(video_path: str, restore: bool, lossless_copy: bool, lossless_aes128: bool, force: bool) -> tuple[bool, str]:
    aes_m3u8 = detect_aes128_playlist(video_path)
    if aes_m3u8:
        if lossless_copy and lossless_aes128 and restore:
            return False, "SẼ GIẢI MÃ AES-128 -> MP4 (-c copy) | trạng thái=đã mã hóa AES-128"
        return True, "BỎ QUA | trạng thái=đã mã hóa AES-128"

    info = get_media_info(video_path)
    bit_note = f" {info['pix_fmt']}" if info.get("is_10bit") else ""
    meta = f"{info['width']}x{info['height']}, video={info['video_codec']}{bit_note}, audio={info['audio_codec'] or 'none'}"
    if info["is_scrambled"]:
        state = "đã scramble v6"
    elif info["is_lossless_fmp4"]:
        state = "đã đóng gói lossless fMP4"
    else:
        state = "video gốc/chưa tag"

    if lossless_copy and lossless_aes128:
        if restore:
            return True, f"BỎ QUA | {meta}, trạng thái={state}"
        will_skip = (not force) and (info["is_scrambled"] or info["is_lossless_fmp4"])
        return will_skip, f"{'BỎ QUA' if will_skip else 'SẼ MÃ HÓA AES-128 (-c copy)'} | {meta}, trạng thái={state}"

    if lossless_copy and not lossless_aes128:
        if restore:
            will_skip = (not force) and (not info["is_lossless_fmp4"])
            return will_skip, f"{'BỎ QUA' if will_skip else 'SẼ KHÔI PHỤC fMP4 -> MP4 (-c copy)'} | {meta}, trạng thái={state}"
        will_skip = (not force) and (info["is_lossless_fmp4"] or info["is_scrambled"])
        return will_skip, f"{'BỎ QUA' if will_skip else 'SẼ ĐÓNG GÓI LOSSLESS fMP4 (-c copy)'} | {meta}, trạng thái={state}"

    # Visual v6
    if restore:
        will_skip = (not force) and (not info["is_scrambled"])
        return will_skip, f"{'BỎ QUA' if will_skip else 'SẼ KHÔI PHỤC v6'} | {meta}, trạng thái={state}"
    will_skip = (not force) and (info["is_scrambled"] or info["is_lossless_fmp4"])
    return will_skip, f"{'BỎ QUA' if will_skip else 'SẼ SCRAMBLE v6'} | {meta}, trạng thái={state}"


def batch_process_dir(
    target_dir: str,
    passphrase: str,
    restore: bool = False,
    lossless_copy: bool = False,
    lossless_aes128: bool = True,
    create_m3u8: bool = True,
    hls_time: int = 4,
    url_encode_m3u8_uri: bool = True,
    aes_key_filename: str = AES_KEY_FILENAME,
    aes_key_uri: str = AES_KEY_URI,
    overwrite: bool = True,
    use_nvenc: bool = True,
    gpu_index: int = GPU_INDEX,
    max_workers: int = MAX_WORKERS,
    auto_reencode_broken: bool = AUTO_REENCODE_BROKEN_LOSSLESS,
    reencode_h264_10bit: bool = REENCODE_H264_10BIT,
    max_segment_reencode_sec: int = MAX_SEGMENT_REENCODE_SEC,
    test_seconds: int = 0,
    force: bool = False,
    dry_run: bool = False,
):
    if test_seconds > 0 and overwrite and not dry_run:
        raise ValueError(
            "CẢNH BÁO AN TOÀN: Không được bật OVERWRITE_ORIGINAL=True khi TEST_SECONDS > 0 "
            "(sẽ ghi đè làm mất phần còn lại của video gốc)."
        )

    abs_dir = os.path.abspath(target_dir)
    videos = find_videos_same_dir(abs_dir)
    workers = max(1, int(max_workers))
    needs_gpu = use_nvenc and (not dry_run) and (not lossless_copy or (auto_reencode_broken and not restore))
    resolved_gpu, gpu_info = select_gpu(gpu_index, use_nvenc=needs_gpu, interactive=True)

    mode_name = _describe_mode(restore, lossless_copy, lossless_aes128)
    if overwrite:
        out_subdir = None
    elif restore:
        out_subdir = os.path.join(abs_dir, "restored_out")
    elif lossless_copy:
        out_subdir = os.path.join(abs_dir, "lossless_aes128_out" if lossless_aes128 else "lossless_fmp4_out")
    else:
        out_subdir = os.path.join(abs_dir, "scrambled_out")

    print("=" * 76)
    print(f"Chế độ       : {mode_name}")
    print(f"Thư mục      : {abs_dir} (chỉ cùng cấp, tìm thấy {len(videos)} file video)")
    print(f"Ghi đè gốc   : {'CÓ (tiết kiệm ổ cứng)' if overwrite else f'KHÔNG (xuất vào {out_subdir})'}")
    if lossless_copy:
        if restore:
            print(f"Định dạng    : MP4 chuẩn (+faststart, -c copy){' + tự xóa file cũ/.m3u8' if overwrite else ''}")
        elif lossless_aes128:
            key_disp = aes_key_uri.strip() or aes_key_filename
            print(f"Đầu ra       : HLS AES-128 single-file .ts + .m3u8 (segment ~{hls_time}s tự co giãn, key URI: {key_disp})")
        else:
            print(f"Đầu ra       : fMP4 single-file .mp4 + .m3u8 (segment ~{hls_time}s tự co giãn, URL-encode URI: {url_encode_m3u8_uri})")
        seg_cap = f"<= {max_segment_reencode_sec}s" if max_segment_reencode_sec > 0 else "tự co giãn (chỉ sửa ca 1 keyframe)"
        gpu_desc = format_gpu_label(resolved_gpu, gpu_info) if needs_gpu else "không dùng"
        print(
            f"Xử lý video  : -c:v copy (0% mất chất lượng) | Tự sửa file dị: {auto_reencode_broken} ({seg_cap})"
        )
        print(f"GPU fallback : {gpu_desc} | Workers: {workers} | Force: {force} | Dry-run: {dry_run}")
    else:
        if not restore:
            print(f"fMP4 + .m3u8 : {'CÓ' if create_m3u8 else 'KHÔNG'} (segment {hls_time}s, URL-encode URI: {url_encode_m3u8_uri})")
        else:
            print(f"Định dạng    : MP4 chuẩn (+faststart){' + tự xóa .m3u8 cũ' if overwrite else ''}")
        enc_desc = f"NVENC {format_gpu_label(resolved_gpu, gpu_info)}" if use_nvenc else "libx264 (CPU)"
        print(f"Encoder      : {enc_desc} | Workers: {workers} | Force: {force} | Dry-run: {dry_run}")
        if use_nvenc and gpu_info and (gpu_info.get("driver_model", "").upper() == "TCC" or "V100" in gpu_info.get("name", "").upper()):
            print("Chế độ TCC   : NVDEC/NVENC chạy trên GPU đã chọn, libplacebo tự dùng Vulkan WDDM hệ thống.")
    print("=" * 76)

    if not videos:
        print("Không tìm thấy file video nào cùng cấp thư mục.")
        return

    processed = 0
    skipped = 0
    failed: list[tuple[str, str]] = []
    notices: list[str] = []
    notices_lock = threading.Lock()
    t_all = time.perf_counter()

    if dry_run:
        for idx, video_path in enumerate(videos, start=1):
            name = os.path.basename(video_path)
            print(f"\n[{idx}/{len(videos)}] {name}")
            try:
                will_skip, desc = _dry_run_inspect(video_path, restore, lossless_copy, lossless_aes128, force)
                print(f"  -> [{desc}]")
                if will_skip:
                    skipped += 1
                else:
                    processed += 1
            except Exception as exc:
                print(f"  -> [LỖI ĐỌC FILE] {exc}")
                failed.append((name, str(exc)))
    elif workers == 1:
        try:
            for idx, video_path in enumerate(videos, start=1):
                name = os.path.basename(video_path)
                _log(f"\n[{idx}/{len(videos)}] {name}")
                out_path = None
                if not overwrite:
                    stem = os.path.splitext(name)[0]
                    ext_out = ".ts" if (lossless_copy and lossless_aes128 and not restore) else ".mp4"
                    out_path = os.path.join(out_subdir, f"{stem}{ext_out}")
                try:
                    result = process_video(
                        input_path=video_path,
                        output_path=out_path,
                        passphrase=passphrase,
                        restore=restore,
                        lossless_copy=lossless_copy,
                        lossless_aes128=lossless_aes128,
                        create_m3u8=create_m3u8,
                        hls_time=hls_time,
                        url_encode_m3u8_uri=url_encode_m3u8_uri,
                        aes_key_filename=aes_key_filename,
                        aes_key_uri=aes_key_uri,
                        overwrite=overwrite,
                        use_nvenc=use_nvenc,
                        gpu_index=resolved_gpu,
                        auto_reencode_broken=auto_reencode_broken,
                        reencode_h264_10bit=reencode_h264_10bit,
                        max_segment_reencode_sec=max_segment_reencode_sec,
                        test_seconds=test_seconds,
                        force=force,
                        notices_out=notices,
                        show_stats=True,
                        log_prefix="",
                    )
                    if result == "skipped":
                        skipped += 1
                    else:
                        processed += 1
                except Exception as exc:
                    _log(f"[LỖI] {name}: {exc}")
                    failed.append((name, str(exc)))
        except KeyboardInterrupt:
            _terminate_active_procs()
            _log("\n[DỪNG] Người dùng đã nhấn Ctrl+C. File đang xử lý dở đã được hủy file tạm, file gốc vẫn nguyên vẹn.")
    else:
        stop_event = threading.Event()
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

        def worker_task(idx: int, video_path: str) -> tuple[str, str, str | None]:
            name = os.path.basename(video_path)
            prefix = f"[{idx}/{len(videos)}] "
            if stop_event.is_set():
                return name, "cancelled", None

            out_path = None
            if not overwrite:
                stem = os.path.splitext(name)[0]
                ext_out = ".ts" if (lossless_copy and lossless_aes128 and not restore) else ".mp4"
                out_path = os.path.join(out_subdir, f"{stem}{ext_out}")

            local_notices: list[str] = []
            with get_stem_lock(video_path):
                if stop_event.is_set():
                    return name, "cancelled", None
                _log(f"{prefix}[BẮT ĐẦU] {name}")
                try:
                    res = process_video(
                        input_path=video_path,
                        output_path=out_path,
                        passphrase=passphrase,
                        restore=restore,
                        lossless_copy=lossless_copy,
                        lossless_aes128=lossless_aes128,
                        create_m3u8=create_m3u8,
                        hls_time=hls_time,
                        url_encode_m3u8_uri=url_encode_m3u8_uri,
                        aes_key_filename=aes_key_filename,
                        aes_key_uri=aes_key_uri,
                        overwrite=overwrite,
                        use_nvenc=use_nvenc,
                        gpu_index=resolved_gpu,
                        auto_reencode_broken=auto_reencode_broken,
                        reencode_h264_10bit=reencode_h264_10bit,
                        max_segment_reencode_sec=max_segment_reencode_sec,
                        test_seconds=test_seconds,
                        force=force,
                        notices_out=local_notices,
                        stop_event=stop_event,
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
                    _log(f"{prefix}[LỖI] {name}: {exc}")
                    return name, "failed", str(exc)

        executor = concurrent.futures.ThreadPoolExecutor(max_workers=workers)
        pending: set[concurrent.futures.Future] = set()
        interrupted = False
        try:
            for idx, vp in enumerate(videos, start=1):
                pending.add(executor.submit(worker_task, idx, vp))

            while pending:
                done, pending = concurrent.futures.wait(
                    pending, timeout=0.2, return_when=concurrent.futures.FIRST_COMPLETED
                )
                for fut in done:
                    fname, status, err = fut.result()
                    if status == "processed":
                        processed += 1
                    elif status == "skipped":
                        skipped += 1
                    elif status == "failed":
                        failed.append((fname, err or "unknown error"))
        except KeyboardInterrupt:
            interrupted = True
            stop_event.set()
            for fut in pending:
                fut.cancel()
            _terminate_active_procs()
            _log("\n[DỪNG] Người dùng đã nhấn Ctrl+C. Đang dừng các luồng FFmpeg và dọn sạch file tạm...")
        finally:
            executor.shutdown(wait=True, cancel_futures=True)
            if interrupted:
                _log("[DỪNG] Đã dọn sạch toàn bộ file tạm; các file gốc chưa hoàn tất vẫn nguyên vẹn.")

    total_time = time.perf_counter() - t_all
    print("\n" + "=" * 76)
    print(f"TỔNG KẾT ({total_time:.1f}s): Thành công={processed} | Bỏ qua={skipped} | Lỗi={len(failed)}")
    if lossless_copy and lossless_aes128 and not restore and processed > 0 and not dry_run:
        key_dir = abs_dir if overwrite else out_subdir
        print(
            f"[LƯU Ý BẢO MẬT] File khóa 16-byte đã lưu tại: {os.path.join(key_dir, aes_key_filename)}\n"
            f"  -> Không upload file .key công khai cùng video lên Drive nếu muốn bảo mật tuyệt đối "
            f"(hãy đặt key ở server/localhost riêng và điền AES_KEY_URI)."
        )
    if notices:
        print("Lưu ý / file xử lý đặc biệt:")
        for note in notices:
            print(f"  - {note}")
    if failed:
        print("Danh sách file lỗi:")
        for fname, err in failed:
            print(f"  - {fname}: {err}")
    print("=" * 76)


def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "Scramble / Restore hàng loạt video: hỗ trợ cả 2 chế độ — "
            "Scramble hình ảnh v6 (20x15 xem trên web Drive) và Lossless bit-by-bit (-c copy fMP4 hoặc HLS AES-128 cho WebDAV), "
            "hỗ trợ chọn GPU (dual-GPU / TCC) và chạy đa luồng."
        )
    )
    action_group = parser.add_mutually_exclusive_group()
    action_group.add_argument("--restore", dest="restore", action="store_true", help="Khôi phục về video MP4 gốc")
    action_group.add_argument("--scramble", dest="restore", action="store_false", help="Mã hóa / Đóng gói (mặc định theo RESTORE_MODE)")
    parser.set_defaults(restore=RESTORE_MODE)

    method_group = parser.add_mutually_exclusive_group()
    method_group.add_argument("--lossless", dest="lossless_copy", action="store_true", help="Chế độ Lossless bit-by-bit (-c copy, 0%% mất chất lượng)")
    method_group.add_argument("--visual-v6", dest="lossless_copy", action="store_false", help="Chế độ Scramble hình ảnh v6 (20x15, re-encode)")
    parser.set_defaults(lossless_copy=LOSSLESS_COPY_MODE)

    aes_group = parser.add_mutually_exclusive_group()
    aes_group.add_argument("--aes128", dest="lossless_aes128", action="store_true", help="Khi --lossless: mã hóa HLS AES-128 single-file (.ts + .m3u8)")
    aes_group.add_argument("--fmp4-only", dest="lossless_aes128", action="store_false", help="Khi --lossless: remux thuần fMP4 (.mp4 + .m3u8) cho rclone crypt")
    parser.set_defaults(lossless_aes128=LOSSLESS_AES128)

    parser.add_argument("--dir", dest="target_dir", default=None, help="Thư mục chứa video cần chạy hàng loạt (mặc định: thư mục chứa script)")
    parser.add_argument("--input", dest="single_input", default=None, help="Chỉ xử lý 1 file video lẻ thay vì hàng loạt")
    parser.add_argument("--output", dest="single_output", default=None, help="File đầu ra khi dùng --input với --no-overwrite")
    parser.add_argument("--passphrase", default=PASSPHRASE, help="Mật khẩu scramble/restore/AES-128")

    ow_group = parser.add_mutually_exclusive_group()
    ow_group.add_argument("--overwrite", dest="overwrite", action="store_true", help="Ghi đè trực tiếp file gốc")
    ow_group.add_argument("--no-overwrite", dest="overwrite", action="store_false", help="Không ghi đè, xuất sang thư mục con")
    parser.set_defaults(overwrite=OVERWRITE_ORIGINAL)

    m3u8_group = parser.add_mutually_exclusive_group()
    m3u8_group.add_argument("--m3u8", dest="create_m3u8", action="store_true", help="Tạo fMP4 single-file + .m3u8 khi scramble v6")
    m3u8_group.add_argument("--no-m3u8", dest="create_m3u8", action="store_false", help="Chỉ xuất MP4 +faststart không tạo .m3u8 (chế độ v6)")
    parser.set_defaults(create_m3u8=CREATE_M3U8)

    parser.add_argument("--hls-time", type=int, default=HLS_TIME, help="Độ dài mỗi segment .m3u8 (giây)")
    parser.add_argument("--raw-m3u8-uri", dest="url_encode_m3u8_uri", action="store_false", default=URL_ENCODE_M3U8_URI,
                        help="Không percent-encode tên file trong .m3u8")
    parser.add_argument("--aes-key-file", dest="aes_key_filename", default=AES_KEY_FILENAME, help="Tên file khóa 16-byte khi dùng --aes128")
    parser.add_argument("--aes-key-uri", dest="aes_key_uri", default=AES_KEY_URI, help="URI khóa ghi trong #EXT-X-KEY (mặc định theo tên file khóa)")
    parser.add_argument("--cpu", dest="use_nvenc", action="store_false", default=USE_NVENC, help="Dùng CPU libx264 thay vì GPU NVENC")
    parser.add_argument("--gpu", dest="gpu_index", type=int, default=GPU_INDEX,
                        help="Chỉ số GPU NVIDIA theo nvidia-smi (-1 = tự quét / hiện menu nếu >=2 GPU; 0, 1... = cố định)")
    parser.add_argument("--workers", dest="max_workers", type=int, default=MAX_WORKERS,
                        help="Số video xử lý song song (mặc định 1; có thể dùng 2-3 trên Tesla V100)")

    fix_group = parser.add_mutually_exclusive_group()
    fix_group.add_argument("--auto-fix", dest="auto_reencode_broken", action="store_true", help="Khi --lossless: tự re-encode riêng file dị (codec lạ, lỗi cấu trúc, 1 keyframe)")
    fix_group.add_argument("--no-auto-fix", dest="auto_reencode_broken", action="store_false", help="Khi --lossless: thuần -c copy 100%%, không tự re-encode")
    parser.set_defaults(auto_reencode_broken=AUTO_REENCODE_BROKEN_LOSSLESS)
    parser.add_argument("--fix-10bit", dest="reencode_h264_10bit", action="store_true", default=REENCODE_H264_10BIT, help="Tự chuyển H.264 10-bit về 8-bit khi --auto-fix bật")
    parser.add_argument("--max-seg-sec", dest="max_segment_reencode_sec", type=int, default=MAX_SEGMENT_REENCODE_SEC, help="0=tự co giãn; >0=tự re-encode nếu có đoạn dài hơn N giây")
    parser.add_argument("--test-seconds", type=int, default=TEST_SECONDS, help="Chỉ xuất thử N giây đầu (cần --no-overwrite)")
    parser.add_argument("--force", action="store_true", default=FORCE_PROCESS, help="Ép xử lý bỏ qua kiểm tra tag trạng thái")
    parser.add_argument("--dry-run", action="store_true", default=DRY_RUN, help="Chỉ xem trước danh sách file sẽ xử lý")
    parser.add_argument("--gui", action="store_true", default=False, help="Mở giao diện đồ họa (PyQt6)")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    if args.gui:
        import scramble_gdrive_gui
        scramble_gdrive_gui.main()
        sys.exit(0)
    script_dir = os.path.dirname(os.path.abspath(__file__))

    if args.single_input is not None or not BATCH_SAME_DIR:
        target_file = args.single_input or os.path.join(script_dir, SINGLE_INPUT_FILE)
        out_file = args.single_output
        if not args.overwrite and not out_file:
            stem = os.path.splitext(os.path.basename(target_file))[0]
            if args.restore:
                suffix = "_restored.mp4"
            elif args.lossless_copy:
                suffix = "_aes128.ts" if args.lossless_aes128 else "_fmp4.mp4"
            else:
                suffix = "_scrambled_v6.mp4"
            out_file = os.path.join(os.path.dirname(os.path.abspath(target_file)), stem + suffix)
        needs_gpu = args.use_nvenc and (not args.lossless_copy or (args.auto_reencode_broken and not args.restore))
        resolved_gpu, gpu_info = select_gpu(args.gpu_index, use_nvenc=needs_gpu, interactive=True)
        if needs_gpu:
            _log(f"[GPU] Đang dùng {format_gpu_label(resolved_gpu, gpu_info)}")
        process_video(
            input_path=target_file,
            output_path=out_file,
            passphrase=args.passphrase,
            restore=args.restore,
            lossless_copy=args.lossless_copy,
            lossless_aes128=args.lossless_aes128,
            create_m3u8=args.create_m3u8,
            hls_time=args.hls_time,
            url_encode_m3u8_uri=args.url_encode_m3u8_uri,
            aes_key_filename=args.aes_key_filename,
            aes_key_uri=args.aes_key_uri,
            overwrite=args.overwrite,
            use_nvenc=args.use_nvenc,
            gpu_index=resolved_gpu,
            auto_reencode_broken=args.auto_reencode_broken,
            reencode_h264_10bit=args.reencode_h264_10bit,
            max_segment_reencode_sec=args.max_segment_reencode_sec,
            test_seconds=args.test_seconds,
            force=args.force,
        )
    else:
        batch_process_dir(
            target_dir=args.target_dir or script_dir,
            passphrase=args.passphrase,
            restore=args.restore,
            lossless_copy=args.lossless_copy,
            lossless_aes128=args.lossless_aes128,
            create_m3u8=args.create_m3u8,
            hls_time=args.hls_time,
            url_encode_m3u8_uri=args.url_encode_m3u8_uri,
            aes_key_filename=args.aes_key_filename,
            aes_key_uri=args.aes_key_uri,
            overwrite=args.overwrite,
            use_nvenc=args.use_nvenc,
            gpu_index=args.gpu_index,
            max_workers=args.max_workers,
            auto_reencode_broken=args.auto_reencode_broken,
            reencode_h264_10bit=args.reencode_h264_10bit,
            max_segment_reencode_sec=args.max_segment_reencode_sec,
            test_seconds=args.test_seconds,
            force=args.force,
            dry_run=args.dry_run,
        )
