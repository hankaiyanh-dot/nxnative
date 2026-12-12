#!/usr/bin/env python3
"""Build local same-frame AA comparisons; original PNGs are never modified.

Uses only Python's standard library for a self-contained HTML contact sheet.
If Pillow is already installed, also exports full-resolution PNG sheets and
integer nearest-neighbor ROI sheets. Never invokes the renderer or a browser.
ROI coordinates refer to the 1280x720 output images, with top-left origin.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
import struct
from datetime import datetime, timezone

MODES = ("off", "ssaa", "fxaa", "smaa")
LABELS = {"off": "关闭（双线性）", "ssaa": "SSAA", "fxaa": "FXAA", "smaa": "SMAA"}


def read_png(path: Path) -> tuple[bytes, tuple[int, int]]:
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError(f"Not a PNG with an IHDR header: {path}")
    return data, struct.unpack(">II", data[16:24])


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_rois(path: Path, size: tuple[int, int]) -> list[dict]:
    if not path.exists():
        return []
    rois = json.loads(path.read_text())
    if not isinstance(rois, list):
        raise ValueError("ROI config must be a JSON list")
    seen = set()
    for roi in rois:
        key, box = roi.get("id"), roi.get("box")
        if not isinstance(key, str) or not key or key in seen:
            raise ValueError("Each ROI needs a unique nonempty id")
        if not all(c.isascii() and (c.isalnum() or c in "-_") for c in key):
            raise ValueError(f"Unsafe ROI id: {key}")
        seen.add(key)
        if not isinstance(box, list) or len(box) != 4 or any(type(v) is not int for v in box):
            raise ValueError(f"ROI {key}: box must contain four integers [x,y,width,height]")
        x, y, w, h = box
        if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > size[0] or y + h > size[1]:
            raise ValueError(f"ROI {key} lies outside {size}: {box}")
        if not isinstance(roi.get("label"), str):
            raise ValueError(f"ROI {key} needs a label")
    return rois


def replay_proof(root: Path, source_hash: str, hashes: dict[str, str]) -> dict:
    """Validate the adjacent run record against the actual immutable PNGs."""
    path = root / "compare" / "replay-provenance.json"
    raw = path.read_bytes()
    record = json.loads(raw)
    if Path(record.get("source", "")).resolve() != root / "source-3840.png":
        raise ValueError("Replay record names a different raw source")
    if record.get("source_dimensions") != [3840, 2160] or record.get("output_dimensions") != [1280, 720]:
        raise ValueError("Replay record dimensions do not match this comparison")
    executable_hash = record.get("executable_sha256", "")
    if len(executable_hash) != 64 or any(c not in "0123456789abcdef" for c in executable_hash):
        raise ValueError("Replay record needs an executable SHA-256")
    encoder = "present_offscreen_m4 via t_present_ssaa_toggle; no reference-linear substitution"
    if record.get("production_encoder") != encoder:
        raise ValueError("Replay record does not identify the expected production encoder")
    results = record.get("results", [])
    if len(results) != 4 or {r.get("mode") for r in results} != set(MODES):
        raise ValueError("Replay record must contain exactly one result for each mode")
    for result in results:
        mode = result["mode"]
        if type(result.get("exit")) is not int or result["exit"] != 0:
            raise ValueError(f"Replay failed for {mode}")
        if result.get("source_sha256") != source_hash or result.get("sha256") != hashes[mode]:
            raise ValueError(f"Replay source/output hash mismatch for {mode}")
        if Path(result.get("output", "")).resolve() != root / "compare" / f"{mode}.png":
            raise ValueError(f"Replay record names a different output for {mode}")
    return {
        "record_file": "compare/replay-provenance.json", "record_sha256": sha(raw),
        "executable_sha256_from_record": executable_hash, "encoder_from_record": encoder,
        "four_modes_exit_zero": True, "source_and_output_hashes_verified": True,
    }


HTML = r'''<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>NFS 同一帧抗锯齿对照</title>
<style>
:root{color-scheme:dark;--bg:#101216;--panel:#191d24;--line:#343c49;--muted:#aab4c3}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:#f1f4f8;font:15px/1.6 system-ui,-apple-system,"Arial Unicode MS",sans-serif}
main{max-width:1500px;padding:28px 24px 52px;margin:auto}h1{font-size:28px;margin:0 0 8px}h2{font-size:20px;margin:30px 0 8px}
p{margin:8px 0;color:var(--muted)}.tag{display:inline-block;background:#22332b;color:#b7e8c8;padding:3px 9px;border-radius:6px;margin:8px 0}
.toolbar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:14px 0}button{border:1px solid var(--line);border-radius:6px;padding:7px 13px;background:#222936;color:inherit;cursor:pointer}button[aria-pressed=true]{background:#d9e7ff;color:#10213c}
.scroll{overflow:auto;border:1px solid var(--line);border-radius:9px;background:#080a0d;max-width:100%}.sheet{display:grid;grid-template-columns:repeat(2,max-content);gap:12px;padding:12px;width:max-content}.roi-grid{display:grid;grid-template-columns:repeat(4,max-content);gap:10px;padding:12px;width:max-content}
figure{margin:0;background:var(--panel);border:1px solid var(--line);width:max-content}figcaption{padding:6px 10px;line-height:1.4;font-weight:600}.full-image{display:block;max-width:none;image-rendering:pixelated}.roi-window{position:relative;overflow:hidden;background:#000}.roi-image{position:absolute;display:block;max-width:none;image-rendering:pixelated}
.roi-meta{font-size:13px;color:var(--muted);font-family:ui-monospace,monospace}details{margin-top:28px;border-top:1px solid var(--line);padding-top:12px}summary{cursor:pointer}pre{font:12px/1.6 ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere;color:var(--muted)}.note{border-left:3px solid #6d8ab6;padding:8px 14px;background:#171f2b;margin:18px 0}
</style>
<main>
<h1>同一帧 · 四种呈现 AA</h1>
<p>同一张 3840×2160 游戏源图，分别通过现有生产呈现编码器输出为 1280×720。四张结果的原始 PNG 字节直接嵌入此本地页面。</p>
<div class="tag" id="settings"></div>
<p>参数来自同目录启动记录；图像本身不能证明运行参数。比较区域使用相同的输出坐标，所有模式共享同一放大倍数。</p>
<div class="note">这是静态单帧比较，不能证明动态闪烁、运动稳定性或性能。页面不预设画质优劣结论。</div>
<h2>完整画面</h2>
<p>默认按 1:1 图像像素展示，可水平滚动。紧凑预览仅用于定位；判断细节请使用 1:1 或下方整数倍局部。</p>
<p>另存的 PNG 拼图保持原像素：全图左上关闭、右上 SSAA、左下 FXAA、右下 SMAA；局部拼图从左到右依次为关闭、SSAA、FXAA、SMAA。</p>
<div class="toolbar"><span>全图：</span><button id="native" aria-pressed="true">1:1 像素</button><button id="compact" aria-pressed="false">紧凑预览 50%</button></div>
<div class="scroll"><div class="sheet" id="full"></div></div>
<h2>相同区域局部对照</h2>
<p>2× / 4× 最近邻显示，不增加细节。坐标为输出图像左上角起算的整数像素；各区域支持水平滚动。倍数以 CSS 像素计，建议浏览器保持 100% 缩放；物理屏幕像素还受系统缩放影响。</p>
<div class="toolbar"><span>局部放大：</span><button id="zoom2" aria-pressed="true">2× 最近邻</button><button id="zoom4" aria-pressed="false">4× 最近邻</button></div>
<div id="regions"></div>
<details><summary>输入哈希与生成记录</summary><pre id="manifest"></pre></details>
</main>
<script>
const DATA = __DATA__;
const add=(tag,parent,text)=>{let e=document.createElement(tag);if(text!==undefined)e.textContent=text;parent.append(e);return e;};
const settings=DATA.manifest.recorded_settings;
document.getElementById('settings').textContent=Object.keys(settings).length ? `启动记录：内部 ${settings.DM_UPSCALE||'?'}× · AF ${settings.DM_ANISO||'?'}× · LOD ${settings.DM_TEXTURE_LOD_BIAS??'?'}` : '启动参数：请参照原始采集日志';
const full=document.getElementById('full');
for(const mode of DATA.modes){let f=add('figure',full);add('figcaption',f,DATA.labels[mode]);let img=add('img',f);img.className='full-image';img.src=DATA.images[mode];img.alt=DATA.labels[mode]+'完整画面';img.width=DATA.width;img.height=DATA.height;}
const rois=document.getElementById('regions');
if(!DATA.rois.length)add('p',rois,'局部区域尚未选定；应在检查实际画面后填写 rois.json 并重新生成。');
for(const roi of DATA.rois){add('h2',rois,roi.label);add('p',rois,`x=${roi.box[0]}, y=${roi.box[1]}, w=${roi.box[2]}, h=${roi.box[3]}`).className='roi-meta';let scroll=add('div',rois);scroll.className='scroll';let grid=add('div',scroll);grid.className='roi-grid';for(const mode of DATA.modes){let f=add('figure',grid);add('figcaption',f,DATA.labels[mode]);let win=add('div',f);win.className='roi-window';win.dataset.box=JSON.stringify(roi.box);let img=add('img',win);img.className='roi-image';img.src=DATA.images[mode];img.alt=roi.label+'，'+DATA.labels[mode];}}
function fullScale(s){for(const img of document.querySelectorAll('.full-image')){img.style.width=DATA.width*s+'px';img.style.height=DATA.height*s+'px';}document.getElementById('native').setAttribute('aria-pressed',s===1);document.getElementById('compact').setAttribute('aria-pressed',s===.5);}
function roiScale(s){for(const win of document.querySelectorAll('.roi-window')){const [x,y,w,h]=JSON.parse(win.dataset.box);win.style.width=w*s+'px';win.style.height=h*s+'px';const img=win.firstChild;img.style.width=DATA.width*s+'px';img.style.height=DATA.height*s+'px';img.style.left=-x*s+'px';img.style.top=-y*s+'px';}document.getElementById('zoom2').setAttribute('aria-pressed',s===2);document.getElementById('zoom4').setAttribute('aria-pressed',s===4);}
document.getElementById('native').onclick=()=>fullScale(1);document.getElementById('compact').onclick=()=>fullScale(.5);document.getElementById('zoom2').onclick=()=>roiScale(2);document.getElementById('zoom4').onclick=()=>roiScale(4);roiScale(2);fullScale(1);
document.getElementById('manifest').textContent=JSON.stringify(DATA.manifest,null,2);
</script></html>'''


def png_sheets(root: Path, rois: list[dict]) -> list[str]:
    """Optional CPU-only exports when Pillow is already available."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return []
    font_path = Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf")
    font = ImageFont.truetype(str(font_path), 21) if font_path.exists() else ImageFont.load_default()
    images = {m: Image.open(root / "compare" / f"{m}.png").convert("RGBA") for m in MODES}
    exports = []
    bg = (16, 18, 22, 255)
    pad, label = 12, 40
    canvas = Image.new("RGBA", (1280 * 2 + pad * 3, (720 + label) * 2 + pad * 3), bg)
    draw = ImageDraw.Draw(canvas)
    for i, mode in enumerate(MODES):
        x, y = pad + (i % 2) * (1280 + pad), pad + (i // 2) * (720 + label + pad)
        draw.text((x, y + 5), LABELS[mode], font=font, fill="white")
        canvas.paste(images[mode], (x, y + label))
    canvas.save(root / "contact-sheet.png")
    exports.append("contact-sheet.png")
    for roi in rois:
        x, y, w, h = roi["box"]
        for zoom in (2, 4):
            sheet = Image.new("RGBA", (w * zoom * 4 + pad * 5, h * zoom + label + pad * 2), bg)
            draw = ImageDraw.Draw(sheet)
            for i, mode in enumerate(MODES):
                xx = pad + i * (w * zoom + pad)
                draw.text((xx, pad + 5), LABELS[mode], font=font, fill="white")
                crop = images[mode].crop((x, y, x + w, y + h)).resize((w * zoom, h * zoom), Image.Resampling.NEAREST)
                sheet.paste(crop, (xx, pad + label))
            name = f"roi-{roi['id']}-{zoom}x.png"
            sheet.save(root / name)
            exports.append(name)
    return exports


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--rois", type=Path, help="JSON list: id, label, box=[x,y,width,height]")
    args = parser.parse_args()
    root = args.root.resolve()
    source, source_size = read_png(root / "source-3840.png")
    if source_size != (3840, 2160):
        raise ValueError(f"Expected 3840x2160 raw source; got {source_size}")
    image_data, hashes = {}, {}
    for mode in MODES:
        data, size = read_png(root / "compare" / f"{mode}.png")
        if size != (1280, 720):
            raise ValueError(f"Expected 1280x720 for {mode}; got {size}")
        hashes[mode] = sha(data)
        image_data[mode] = "data:image/png;base64," + base64.b64encode(data).decode("ascii")
    config = args.rois or root / "rois.json"
    rois = load_rois(config, (1280, 720))
    proof = replay_proof(root, sha(source), hashes)
    launch_path = root / "launch.json"
    launch = json.loads(launch_path.read_text()) if launch_path.exists() else {}
    settings = launch.get("settings", {})
    manifest = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "source_file": "source-3840.png", "source_size": list(source_size),
        "source_png_sha256": sha(source),
        "output_size": [1280, 720], "output_png_sha256": hashes,
        "recorded_settings": {k: settings[k] for k in ("DM_UPSCALE", "DM_ANISO", "DM_TEXTURE_LOD_BIAS", "DM_TRILINEAR") if k in settings},
        "host_sha256_from_launch_record": launch.get("host_sha256"),
        "validated_replay_provenance": proof,
        "regions": rois, "roi_coordinates": "output pixels, top-left origin; x,y,width,height",
        "display_scaling": "native 1:1 full images; integer 2x/4x nearest ROI; compact50% for navigation only",
        "input_files_modified": False,
        "limits": "Single static frame; not dynamic flicker, performance or GUI acceptance evidence. Shared-source provenance comes from capture/replay logs, not image similarity.",
    }
    exports = png_sheets(root, rois)
    manifest["optional_png_exports"] = exports
    roi_exports = root / "roi-export-manifest.json"
    if roi_exports.exists():
        manifest["cpu_byte_copy_png_exports"] = json.loads(roi_exports.read_text())
    payload = {"modes": MODES, "labels": LABELS, "width": 1280, "height": 720,
               "images": image_data, "rois": rois, "manifest": manifest}
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    (root / "comparison.html").write_text(HTML.replace("__DATA__", encoded))
    (root / "comparison-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print(f"Created {root / 'comparison.html'} with {len(rois)} regions; inputs unchanged")
    if not exports:
        print("Pillow unavailable: self-contained HTML contact sheet and nearest ROI panels supplied; no installs")


if __name__ == "__main__":
    main()
