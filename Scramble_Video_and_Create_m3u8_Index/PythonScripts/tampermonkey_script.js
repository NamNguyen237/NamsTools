// ==UserScript==
// @name         Google Drive WebGL Grid Unscrambler v6.0 (20x15 Drive-Optimized)
// @namespace    http://tampermonkey.net/
// @version      6.0
// @description  Giải mã thời gian thực video xáo trộn 20x15 (lật ô + đảo màu toàn khung không bàn cờ) tối ưu cho nén Google Drive
// @match        https://drive.google.com/*
// @match        https://youtube.googleapis.com/*
// @match        https://*.googleusercontent.com/*
// @match        http://localhost/*
// @match        http://127.0.0.1/*
// @run-at       document-start
// @grant        GM_getValue
// @grant        GM_setValue
// @grant        GM_addValueChangeListener
// @grant        GM_registerMenuCommand
// ==/UserScript==

(function () {
    'use strict';

    const COLS = 20;
    const ROWS = 15;
    const DEFAULT_SEAM = 2.0; // Bán kính hòa trộn liền viền (pixel), chỉnh nhanh bằng Alt+[ và Alt+]

    const KEY_PASS = 'gdrive_grid_pass_v4';
    const KEY_SEAM = 'gdrive_grid_seam_v6';
    const KEY_HUD = 'gdrive_grid_hud_v4';
    const KEY_CMD = 'gdrive_grid_cmd_v6';

    const isDirectMedia = Boolean(
        (document.contentType && document.contentType.startsWith('video/')) ||
        location.hostname === 'localhost' ||
        location.hostname === '127.0.0.1'
    );

    let activeCleanup = null;
    let activeVideo = null;
    let activeRenderer = null;
    let activeDrawOnce = null;
    let lastCmdTs = 0;

    let hudEl = null;
    let hudStatusEl = null;
    let hudResEl = null;
    let hudSeamEl = null;
    let modalEl = null;
    let inputEl = null;
    let toastEl = null;
    let toastTimer = null;

    function getMountTarget() {
        return document.fullscreenElement || document.documentElement;
    }

    function findActiveVideo() {
        const videos = Array.from(document.querySelectorAll('video'));
        return videos.find(v => v.offsetWidth > 0 && v.offsetHeight > 0) || videos[0] || null;
    }

    function makeKbdBadge(keys, label) {
        const wrap = document.createElement('span');
        Object.assign(wrap.style, {
            display: 'inline-flex',
            alignItems: 'center',
            gap: '4px',
            whiteSpace: 'nowrap'
        });

        const kbd = document.createElement('span');
        kbd.textContent = keys;
        Object.assign(kbd.style, {
            padding: '1px 5px',
            background: 'rgba(255, 255, 255, 0.16)',
            border: '1px solid rgba(255, 255, 255, 0.28)',
            borderRadius: '4px',
            fontSize: '11px',
            fontWeight: '700',
            color: '#fff',
            fontFamily: 'ui-monospace, Consolas, monospace'
        });

        const txt = document.createElement('span');
        txt.textContent = label;
        txt.style.color = 'rgba(255, 255, 255, 0.85)';

        wrap.append(kbd, txt);
        return { wrap, txt };
    }

    function ensureHud() {
        if (!hudEl) {
            hudEl = document.createElement('div');
            Object.assign(hudEl.style, {
                position: 'fixed',
                top: '12px',
                left: '50%',
                transform: 'translateX(-50%)',
                zIndex: '2147483646',
                display: 'none',
                alignItems: 'center',
                flexWrap: 'wrap',
                justifyContent: 'center',
                gap: '10px',
                padding: '6px 12px',
                background: 'rgba(14, 14, 14, 0.72)',
                backdropFilter: 'blur(4px)',
                border: '1px solid rgba(255, 255, 255, 0.2)',
                borderRadius: '8px',
                fontSize: '11.5px',
                fontFamily: 'system-ui, -apple-system, sans-serif',
                pointerEvents: 'none',
                userSelect: 'none',
                boxShadow: '0 2px 12px rgba(0, 0, 0, 0.45)',
                maxWidth: '94vw'
            });

            hudStatusEl = document.createElement('span');
            Object.assign(hudStatusEl.style, {
                fontWeight: '700',
                whiteSpace: 'nowrap'
            });

            hudResEl = document.createElement('span');
            Object.assign(hudResEl.style, {
                fontWeight: '700',
                padding: '1px 6px',
                borderRadius: '4px',
                fontSize: '11px',
                fontFamily: 'ui-monospace, Consolas, monospace',
                borderRight: '1px solid rgba(255, 255, 255, 0.22)',
                paddingRight: '8px',
                whiteSpace: 'nowrap'
            });

            const bToggle = makeKbdBadge('Alt+U', 'Bật/Tắt');
            const bKey = makeKbdBadge('Alt+K', 'Đổi pass');
            const bReset = makeKbdBadge('Alt+X', 'Reset');
            const bSeam = makeKbdBadge('Alt+[ / ]', '');
            hudSeamEl = bSeam.txt;
            const bHide = makeKbdBadge('Alt+H', 'Ẩn');

            hudEl.append(hudStatusEl, hudResEl, bToggle.wrap, bKey.wrap, bReset.wrap, bSeam.wrap, bHide.wrap);
        }

        const target = getMountTarget();
        if (target && hudEl.parentElement !== target) {
            target.appendChild(hudEl);
        }
    }

    function updateHud() {
        const video = findActiveVideo();
        if (!video) {
            if (hudEl) hudEl.style.display = 'none';
            return;
        }

        ensureHud();
        const isVisible = GM_getValue(KEY_HUD, true);
        if (!isVisible) {
            hudEl.style.display = 'none';
            return;
        }

        const hasDriveHeader = (window.self === window.top) && !document.fullscreenElement && !isDirectMedia;
        hudEl.style.top = hasDriveHeader ? '68px' : '12px';

        const seam = Number(GM_getValue(KEY_SEAM, DEFAULT_SEAM));
        if (activeCleanup) {
            hudStatusEl.textContent = '🟢 v6 (20×15)';
            hudStatusEl.style.color = '#4ade80';
            hudEl.style.opacity = '0.78';
        } else {
            hudStatusEl.textContent = '⚪ TẮT (20×15)';
            hudStatusEl.style.color = '#facc15';
            hudEl.style.opacity = '0.92';
        }

        const vh = video.videoHeight || 0;
        if (vh > 0) {
            hudResEl.textContent = `${vh}p`;
            hudResEl.style.color = vh >= 1080 ? '#38bdf8' : (vh >= 720 ? '#fde047' : '#fb923c');
        } else {
            hudResEl.textContent = '...';
            hudResEl.style.color = '#9ca3af';
        }

        hudSeamEl.textContent = `Viền (${seam.toFixed(1)}px)`;
        hudEl.style.display = 'flex';
    }

    function showToast(msg) {
        const target = getMountTarget();
        if (!target) return;

        if (!toastEl) {
            toastEl = document.createElement('div');
            Object.assign(toastEl.style, {
                position: 'fixed',
                top: '56px',
                left: '50%',
                transform: 'translateX(-50%)',
                zIndex: '2147483647',
                padding: '9px 16px',
                background: 'rgba(15, 15, 15, 0.94)',
                color: '#fff',
                border: '1px solid rgba(255, 255, 255, 0.3)',
                borderRadius: '8px',
                fontSize: '13px',
                fontWeight: '600',
                fontFamily: 'system-ui, -apple-system, sans-serif',
                pointerEvents: 'none',
                boxShadow: '0 4px 18px rgba(0, 0, 0, 0.6)',
                transition: 'opacity 0.2s',
                whiteSpace: 'nowrap'
            });
        }

        const hasDriveHeader = (window.self === window.top) && !document.fullscreenElement && !isDirectMedia;
        toastEl.style.top = hasDriveHeader ? '112px' : '56px';
        if (toastEl.parentElement !== target) target.appendChild(toastEl);
        toastEl.textContent = msg;
        toastEl.style.opacity = '1';

        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => {
            if (toastEl) toastEl.style.opacity = '0';
        }, 2400);
    }

    async function deriveSeed(passphrase) {
        const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(passphrase));
        return new DataView(buf).getUint32(0, false);
    }

    function mulberry32(seed) {
        let a = seed >>> 0;
        return function () {
            a = (a + 0x6D2B79F5) >>> 0;
            let t = Math.imul(a ^ (a >>> 15), 1 | a);
            t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
            return (t ^ (t >>> 14)) >>> 0;
        };
    }

    async function buildInverseMaps(passphrase, total) {
        const rng = mulberry32(await deriveSeed(passphrase));
        const perm = Array.from({ length: total }, (_, i) => i);
        for (let i = total - 1; i > 0; i--) {
            const j = rng() % (i + 1);
            [perm[i], perm[j]] = [perm[j], perm[i]];
        }

        const flags = new Uint8Array(total);
        for (let i = 0; i < total; i++) {
            flags[i] = rng() & 3; // Bit 0: flipX | Bit 1: flipY
        }

        const invPerm = new Uint16Array(total);
        const invFlags = new Uint8Array(total);
        for (let dst = 0; dst < total; dst++) {
            const src = perm[dst];
            invPerm[src] = dst;
            invFlags[src] = flags[dst];
        }
        return { invPerm, invFlags };
    }

    function createWebGLRenderer(canvas, invPerm, invFlags, seamPx) {
        const gl = canvas.getContext('webgl', {
            alpha: false,
            antialias: false,
            depth: false,
            stencil: false,
            powerPreference: 'high-performance'
        });
        if (!gl) return null;

        const vsSrc = `
            attribute vec2 a_pos;
            varying vec2 v_uv;
            void main() {
                gl_Position = vec4(a_pos, 0.0, 1.0);
                v_uv = vec2((a_pos.x + 1.0) * 0.5, (1.0 - a_pos.y) * 0.5);
            }
        `;
        const fsSrc = `
            #ifdef GL_FRAGMENT_PRECISION_HIGH
            precision highp float;
            #else
            precision mediump float;
            #endif
            varying vec2 v_uv;
            uniform sampler2D u_video;
            uniform sampler2D u_lut;
            uniform vec2 u_grid;
            uniform vec2 u_res;
            uniform float u_seam;

            vec3 sampleDecodedPx(vec2 px) {
                vec2 tileSize = u_res / u_grid;
                vec2 p = clamp(px, vec2(0.5), u_res - 0.5);
                vec2 tile = clamp(floor(p / tileSize), vec2(0.0), u_grid - 1.0);
                vec2 localPx = clamp(p - tile * tileSize, vec2(0.5), tileSize - 0.5);
                vec2 localUv = localPx / tileSize;

                vec4 lut = texture2D(u_lut, (tile + 0.5) / u_grid);
                vec2 srcTile = floor(lut.rg * 255.0 + 0.5);
                float f = floor(lut.b * 255.0 + 0.5);

                float flipX = mod(f, 2.0);
                float flipY = floor(f * 0.5);

                if (flipX > 0.5) localUv.x = 1.0 - localUv.x;
                if (flipY > 0.5) localUv.y = 1.0 - localUv.y;

                // Phục hồi đồng nhất toàn khung hình (tự nghịch đảo với 1.0 - rgb.bgr)
                return 1.0 - texture2D(u_video, (srcTile + localUv) / u_grid).bgr;
            }

            void main() {
                vec2 tileSize = u_res / u_grid;
                vec2 p = v_uv * u_res;
                vec2 tile = clamp(floor(p / tileSize), vec2(0.0), u_grid - 1.0);
                vec2 local = p - tile * tileSize;

                float m = min(u_seam, min(tileSize.x, tileSize.y) * 0.25);

                float x0 = p.x;
                float x1 = p.x;
                float tx = 0.0;
                if (m > 0.01) {
                    if (local.x < m && tile.x > 0.5) {
                        float sx = tile.x * tileSize.x;
                        x0 = sx - m;
                        x1 = sx + m;
                        tx = (p.x - x0) / (2.0 * m);
                    } else if (local.x > tileSize.x - m && tile.x < u_grid.x - 1.5) {
                        float sx = (tile.x + 1.0) * tileSize.x;
                        x0 = sx - m;
                        x1 = sx + m;
                        tx = (p.x - x0) / (2.0 * m);
                    }
                }

                float y0 = p.y;
                float y1 = p.y;
                float ty = 0.0;
                if (m > 0.01) {
                    if (local.y < m && tile.y > 0.5) {
                        float sy = tile.y * tileSize.y;
                        y0 = sy - m;
                        y1 = sy + m;
                        ty = (p.y - y0) / (2.0 * m);
                    } else if (local.y > tileSize.y - m && tile.y < u_grid.y - 1.5) {
                        float sy = (tile.y + 1.0) * tileSize.y;
                        y0 = sy - m;
                        y1 = sy + m;
                        ty = (p.y - y0) / (2.0 * m);
                    }
                }

                vec3 rgb;
                if (tx <= 0.0 && ty <= 0.0) {
                    rgb = sampleDecodedPx(vec2(x0, y0));
                } else if (ty <= 0.0) {
                    rgb = mix(sampleDecodedPx(vec2(x0, y0)), sampleDecodedPx(vec2(x1, y0)), tx);
                } else if (tx <= 0.0) {
                    rgb = mix(sampleDecodedPx(vec2(x0, y0)), sampleDecodedPx(vec2(x0, y1)), ty);
                } else {
                    vec3 c00 = sampleDecodedPx(vec2(x0, y0));
                    vec3 c10 = sampleDecodedPx(vec2(x1, y0));
                    vec3 c01 = sampleDecodedPx(vec2(x0, y1));
                    vec3 c11 = sampleDecodedPx(vec2(x1, y1));
                    rgb = mix(mix(c00, c10, tx), mix(c01, c11, tx), ty);
                }

                gl_FragColor = vec4(rgb, 1.0);
            }
        `;

        function compile(type, src) {
            const s = gl.createShader(type);
            gl.shaderSource(s, src);
            gl.compileShader(s);
            return s;
        }

        const prog = gl.createProgram();
        gl.attachShader(prog, compile(gl.VERTEX_SHADER, vsSrc));
        gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, fsSrc));
        gl.linkProgram(prog);
        gl.useProgram(prog);

        const buf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, buf);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
        const posLoc = gl.getAttribLocation(prog, 'a_pos');
        gl.enableVertexAttribArray(posLoc);
        gl.vertexAttribPointer(posLoc, 2, gl.FLOAT, false, 0, 0);

        gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
        gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);

        const total = COLS * ROWS;
        const lutData = new Uint8Array(total * 4);
        for (let i = 0; i < total; i++) {
            const dstIdx = invPerm[i];
            lutData[i * 4 + 0] = dstIdx % COLS;
            lutData[i * 4 + 1] = Math.floor(dstIdx / COLS);
            lutData[i * 4 + 2] = invFlags[i];
            lutData[i * 4 + 3] = 255;
        }

        const lutTex = gl.createTexture();
        gl.activeTexture(gl.TEXTURE1);
        gl.bindTexture(gl.TEXTURE_2D, lutTex);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, COLS, ROWS, 0, gl.RGBA, gl.UNSIGNED_BYTE, lutData);

        const vidTex = gl.createTexture();
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(gl.TEXTURE_2D, vidTex);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);

        const resLoc = gl.getUniformLocation(prog, 'u_res');
        const seamLoc = gl.getUniformLocation(prog, 'u_seam');
        gl.uniform1i(gl.getUniformLocation(prog, 'u_video'), 0);
        gl.uniform1i(gl.getUniformLocation(prog, 'u_lut'), 1);
        gl.uniform2f(gl.getUniformLocation(prog, 'u_grid'), COLS, ROWS);
        gl.uniform2f(resLoc, canvas.width || 1920, canvas.height || 1080);
        gl.uniform1f(seamLoc, seamPx);

        return {
            setSeam(val) {
                gl.useProgram(prog);
                gl.uniform1f(seamLoc, val);
            },
            draw(video) {
                gl.viewport(0, 0, canvas.width, canvas.height);
                gl.uniform2f(resLoc, canvas.width, canvas.height);
                gl.activeTexture(gl.TEXTURE0);
                gl.bindTexture(gl.TEXTURE_2D, vidTex);
                gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, video);
                gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
            },
            destroy() {
                gl.deleteTexture(vidTex);
                gl.deleteTexture(lutTex);
                gl.deleteBuffer(buf);
                gl.deleteProgram(prog);
            }
        };
    }

    async function attachToVideo(video, passphrase) {
        if (activeCleanup) activeCleanup();

        const { invPerm, invFlags } = await buildInverseMaps(passphrase, COLS * ROWS);
        const parent = video.parentElement;
        if (!parent) return;
        if (getComputedStyle(parent).position === 'static') {
            parent.style.position = 'relative';
        }

        const videoStyle = getComputedStyle(video);
        const canvas = document.createElement('canvas');
        Object.assign(canvas.style, {
            position: 'absolute',
            pointerEvents: 'none',
            zIndex: videoStyle.zIndex
        });
        video.insertAdjacentElement('afterend', canvas);

        const seamPx = Number(GM_getValue(KEY_SEAM, DEFAULT_SEAM));
        const renderer = createWebGLRenderer(canvas, invPerm, invFlags, seamPx);
        if (!renderer) {
            canvas.remove();
            showToast('⚠️ Trình duyệt không hỗ trợ WebGL');
            return;
        }

        activeVideo = video;
        let running = true;
        let vfcId = null;
        let rafId = null;
        let corsFailed = false;

        function syncLayout() {
            const vw = video.videoWidth;
            const vh = video.videoHeight;
            if (!vw || !vh) return false;

            const vRect = video.getBoundingClientRect();
            const pRect = parent.getBoundingClientRect();
            if (!vRect.width || !vRect.height) return false;

            const videoAspect = vw / vh;
            const elemAspect = vRect.width / vRect.height;
            let drawW = vRect.width;
            let drawH = vRect.height;
            let offsetX = 0;
            let offsetY = 0;

            if (elemAspect > videoAspect) {
                drawW = vRect.height * videoAspect;
                offsetX = (vRect.width - drawW) / 2;
            } else {
                drawH = vRect.width / videoAspect;
                offsetY = (vRect.height - drawH) / 2;
            }

            canvas.style.left = `${vRect.left - pRect.left - parent.clientLeft + offsetX}px`;
            canvas.style.top = `${vRect.top - pRect.top - parent.clientTop + offsetY}px`;
            canvas.style.width = `${drawW}px`;
            canvas.style.height = `${drawH}px`;
            canvas.style.clipPath = video.controls ? 'inset(0 0 54px 0)' : 'none';

            if (canvas.width !== vw || canvas.height !== vh) {
                canvas.width = vw;
                canvas.height = vh;
                updateHud(); // Cập nhật ngay độ phân giải mới khi Drive đổi ABR (360p -> 720p -> 1080p)
            }
            return true;
        }

        function drawOnce() {
            if (!running || video.readyState < 2) return;
            if (!syncLayout()) return;
            try {
                renderer.draw(video);
            } catch (err) {
                if (!corsFailed) {
                    corsFailed = true;
                    console.error('[GridUnscrambler v6] WebGL error:', err);
                    showToast('⚠️ Lỗi CORS/WebGL khi đọc frame');
                }
            }
        }

        function scheduleNext() {
            if (!running) return;
            if ('requestVideoFrameCallback' in video) {
                vfcId = video.requestVideoFrameCallback(() => {
                    drawOnce();
                    scheduleNext();
                });
            } else {
                rafId = requestAnimationFrame(() => {
                    drawOnce();
                    scheduleNext();
                });
            }
        }

        const onUpdate = () => drawOnce();
        video.addEventListener('seeked', onUpdate);
        video.addEventListener('loadeddata', onUpdate);
        video.addEventListener('resize', onUpdate);
        window.addEventListener('resize', onUpdate);
        document.addEventListener('fullscreenchange', onUpdate);

        const ro = new ResizeObserver(onUpdate);
        ro.observe(video);

        activeRenderer = renderer;
        activeDrawOnce = drawOnce;

        activeCleanup = () => {
            running = false;
            activeVideo = null;
            activeRenderer = null;
            activeDrawOnce = null;
            if (vfcId !== null && 'cancelVideoFrameCallback' in video) video.cancelVideoFrameCallback(vfcId);
            if (rafId !== null) cancelAnimationFrame(rafId);
            video.removeEventListener('seeked', onUpdate);
            video.removeEventListener('loadeddata', onUpdate);
            video.removeEventListener('resize', onUpdate);
            window.removeEventListener('resize', onUpdate);
            document.removeEventListener('fullscreenchange', onUpdate);
            ro.disconnect();
            renderer.destroy();
            canvas.remove();
            activeCleanup = null;
            updateHud();
        };

        drawOnce();
        scheduleNext();
        updateHud();
        showToast(`🧩 Đã bật giải mã v6 (${video.videoHeight ? video.videoHeight + 'p' : '20×15'})`);
    }

    function closePassModal() {
        if (modalEl) {
            modalEl.remove();
            modalEl = null;
            inputEl = null;
        }
    }

    function openPassModal(prefill) {
        closePassModal();
        const target = getMountTarget();
        if (!target) return;

        modalEl = document.createElement('div');
        Object.assign(modalEl.style, {
            position: 'fixed',
            top: '50%',
            left: '50%',
            transform: 'translate(-50%, -50%)',
            zIndex: '2147483647',
            padding: '16px 18px',
            background: 'rgba(18, 18, 18, 0.96)',
            color: '#fff',
            border: '1px solid rgba(255, 255, 255, 0.35)',
            borderRadius: '10px',
            boxShadow: '0 8px 30px rgba(0, 0, 0, 0.8)',
            display: 'flex',
            flexDirection: 'column',
            gap: '8px',
            minWidth: '300px',
            fontFamily: 'system-ui, -apple-system, sans-serif'
        });

        const title = document.createElement('div');
        title.textContent = '🔑 Nhập Seed / Passphrase (v6 · 20×15)';
        title.style.fontSize = '13px';
        title.style.fontWeight = '600';

        inputEl = document.createElement('input');
        inputEl.type = 'text';
        inputEl.value = prefill ? GM_getValue(KEY_PASS, '') : '';
        inputEl.placeholder = 'Gõ mật khẩu rồi nhấn Enter...';
        Object.assign(inputEl.style, {
            padding: '8px 10px',
            background: '#2b2b2b',
            color: '#fff',
            border: '1px solid #4c8bf5',
            borderRadius: '6px',
            fontSize: '14px',
            outline: 'none'
        });

        const hint = document.createElement('div');
        hint.textContent = 'Enter: Áp dụng  |  Tab: Ẩn/Hiện  |  Esc: Hủy';
        hint.style.fontSize = '11px';
        hint.style.color = '#aaa';

        modalEl.append(title, inputEl, hint);
        target.appendChild(modalEl);

        setTimeout(() => {
            if (inputEl) {
                inputEl.focus();
                inputEl.select();
            }
        }, 0);
    }

    function sendCommand(action, value = null) {
        const cmd = { action, value, ts: Date.now() + Math.random() };
        GM_setValue(KEY_CMD, cmd);
        setTimeout(() => handleCommand(cmd), 0);
    }

    async function handleCommand(cmd) {
        if (!cmd || cmd.ts === lastCmdTs) return;
        lastCmdTs = cmd.ts;

        if (cmd.action === 'close_modal') {
            closePassModal();
            return;
        }

        const video = findActiveVideo();
        if (!video) return;

        if (cmd.action === 'on') {
            const pass = GM_getValue(KEY_PASS, '');
            if (pass) await attachToVideo(video, pass);
        } else if (cmd.action === 'off') {
            if (activeCleanup) {
                activeCleanup();
                showToast('⏹ Đã tắt giải mã');
            }
        } else if (cmd.action === 'toggle') {
            if (activeCleanup) {
                activeCleanup();
                showToast('⏹ Đã tắt giải mã');
            } else {
                const pass = GM_getValue(KEY_PASS, '');
                if (pass) await attachToVideo(video, pass);
            }
        } else if (cmd.action === 'seam') {
            const val = Number(cmd.value);
            if (activeRenderer) {
                activeRenderer.setSeam(val);
                if (activeDrawOnce) activeDrawOnce();
            }
            updateHud();
            showToast(`📐 Mịn viền nối ô: ${val.toFixed(1)}px`);
        } else if (cmd.action === 'hud') {
            updateHud();
            showToast(cmd.value ? '👁 Đã hiện thanh phím tắt' : '🙈 Đã ẩn thanh phím tắt (Alt+H để hiện lại)');
        }
    }

    if (typeof GM_addValueChangeListener === 'function') {
        GM_addValueChangeListener(KEY_CMD, (_name, _oldVal, newVal) => {
            handleCommand(newVal);
        });
    }

    function startDomWatch() {
        const root = document.documentElement;
        if (!root) return;
        const observer = new MutationObserver(() => {
            if (activeCleanup && (!activeVideo || !document.contains(activeVideo))) {
                activeCleanup();
            }
            updateHud();
        });
        observer.observe(root, { childList: true, subtree: true });
        document.addEventListener('fullscreenchange', updateHud);
        updateHud();
    }

    if (document.documentElement) {
        startDomWatch();
    } else {
        window.addEventListener('DOMContentLoaded', startDomWatch, { once: true });
    }

    window.addEventListener('keydown', (e) => {
        if (modalEl && inputEl) {
            if (e.key === 'Enter') {
                e.preventDefault();
                e.stopImmediatePropagation();
                const pass = inputEl.value;
                if (!pass) {
                    showToast('⚠️ Mật khẩu không được để trống');
                    return;
                }
                GM_setValue(KEY_PASS, pass);
                closePassModal();
                sendCommand('on');
                return;
            }
            if (e.key === 'Escape') {
                e.preventDefault();
                e.stopImmediatePropagation();
                closePassModal();
                return;
            }
            if (e.key === 'Tab') {
                e.preventDefault();
                e.stopImmediatePropagation();
                inputEl.type = inputEl.type === 'text' ? 'password' : 'text';
                inputEl.focus();
                return;
            }
            e.stopImmediatePropagation();
            if (document.activeElement !== inputEl) inputEl.focus();
            return;
        }

        const tag = e.target && e.target.tagName;
        if (tag === 'INPUT' || tag === 'TEXTAREA' || (e.target && e.target.isContentEditable)) return;

        if (!e.altKey || e.ctrlKey || e.metaKey) return;

        if (e.code === 'KeyU') {
            e.preventDefault();
            e.stopImmediatePropagation();
            const saved = GM_getValue(KEY_PASS, '');
            if (!saved) {
                openPassModal(false);
            } else {
                sendCommand('toggle');
            }
        } else if (e.code === 'KeyK') {
            e.preventDefault();
            e.stopImmediatePropagation();
            openPassModal(true);
        } else if (e.code === 'KeyX') {
            e.preventDefault();
            e.stopImmediatePropagation();
            GM_setValue(KEY_PASS, '');
            sendCommand('off');
            openPassModal(false);
            showToast('🔄 Đã xóa mật khẩu cũ — nhập mật khẩu mới');
        } else if (e.code === 'KeyH') {
            e.preventDefault();
            e.stopImmediatePropagation();
            const next = !GM_getValue(KEY_HUD, true);
            GM_setValue(KEY_HUD, next);
            sendCommand('hud', next);
        } else if (e.code === 'BracketLeft' || e.code === 'BracketRight') {
            e.preventDefault();
            e.stopImmediatePropagation();
            const cur = Number(GM_getValue(KEY_SEAM, DEFAULT_SEAM));
            const step = e.code === 'BracketRight' ? 0.5 : -0.5;
            const next = Math.max(0, Math.min(6.0, Math.round((cur + step) * 10) / 10));
            GM_setValue(KEY_SEAM, next);
            sendCommand('seam', next);
        }
    }, true);

    ['keyup', 'keypress'].forEach(evt => {
        window.addEventListener(evt, (e) => {
            if (modalEl) e.stopImmediatePropagation();
        }, true);
    });

    if (typeof GM_registerMenuCommand === 'function') {
        GM_registerMenuCommand('🧩 Bật / Tắt giải mã (Alt+U)', () => {
            if (!GM_getValue(KEY_PASS, '')) openPassModal(false);
            else sendCommand('toggle');
        });
        GM_registerMenuCommand('🔑 Nhập / Đổi Passphrase (Alt+K)', () => openPassModal(true));
        GM_registerMenuCommand('🔄 Reset mật khẩu (Alt+X)', () => {
            GM_setValue(KEY_PASS, '');
            sendCommand('off');
            openPassModal(false);
        });
        GM_registerMenuCommand('👁 Ẩn / Hiện thanh phím tắt (Alt+H)', () => {
            const next = !GM_getValue(KEY_HUD, true);
            GM_setValue(KEY_HUD, next);
            sendCommand('hud', next);
        });
    }
})();