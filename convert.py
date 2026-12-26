#!/usr/bin/env python3
import argparse, os, subprocess, sys, tempfile, time
from pathlib import Path

from PIL import Image, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ddmap

VIDEO_EXT = {'.mp4', '.mkv', '.gif', '.webm', '.mov', '.avi'}
IMAGE_EXT = {'.png', '.jpg', '.jpeg', '.webp', '.avif', '.bmp'}


# ---------- image loading / cropping ----------
def load_frame(path, size):
    """Open any PIL-supported image -> RGBA bytes at exactly size (cover + centre crop)."""
    im = Image.open(path)
    im = im.convert('RGBA')
    im = ImageOps.fit(im, size, method=Image.Resampling.LANCZOS)
    return im.tobytes(), im


def video_frames(path, fps, seconds, size, ffmpeg='ffmpeg'):
    """Extract frames with ffmpeg (fps filter), cover-cropped to size.
    Returns (list[bytes], n) – frames are RGBA raw, NOT kept as files."""
    W, H = size
    # scale to cover then crop centre:  scale=W:H:force_original_aspect_ratio=increase,crop=W:H
    vf = ('fps=%s,scale=%d:%d:force_original_aspect_ratio=increase:flags=lanczos,'
          'crop=%d:%d' % (fps, W, H, W, H))
    cmd = [ffmpeg, '-v', 'error', '-y']
    if seconds and seconds > 0:
        cmd += ['-t', str(seconds)]
    cmd += ['-i', path, '-vf', vf, '-frames:v', str(int(round(fps * seconds)) + 1),
            '-f', 'rawvideo', '-pix_fmt', 'rgba', '-']
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0 or not p.stdout:
        raise RuntimeError('ffmpeg failed: %s' % p.stderr.decode('utf-8', 'ignore')[:500])
    n = len(p.stdout) // (W * H * 4)
    frames = [p.stdout[i * W * H * 4:(i + 1) * W * H * 4] for i in range(n)]
    return frames, n


def aspect_class(w, h):
    r = w / h if h else 0
    if abs(r - 16 / 9) < abs(r - 16 / 10):
        return '16:9'
    return '16:10'


def pick_target_size(aspect, size_arg):
    if size_arg and size_arg != 'auto':
        w, h = map(int, size_arg.lower().split('x'))
        return (w, h)
    return ddmap.CLASS_SIZE[aspect]


def out_name(src, suffix):
    stem = Path(src).stem
    return '%s%s' % (stem, suffix)


def main(argv=None):
    ap = argparse.ArgumentParser(description='DDNet 主页背景 map 转换器')
    ap.add_argument('inputs', nargs='+', help='图片/视频文件，或目录')
    ap.add_argument('-o', '--out', default='out', help='输出目录')
    ap.add_argument('--aspect', choices=['16:9', '16:10'], default='16:9',
                    help='分辨率类: 16:9(1920x1080 类) / 16:10(1920x1200 类); 默认 16:9')
    ap.add_argument('--size', default='auto', help='画布像素, auto -> 按 aspect 4K (3840x2160 / 3840x2400)')
    ap.add_argument('--fps', type=int, default=30, help='动态地图帧率 (默认 30, 教程建议)')
    ap.add_argument('--seconds', type=float, default=1.0, help='动态地图循环时长秒 (默认 1.0)')
    ap.add_argument('--max-frames', type=int, default=30, help='动态地图帧数上限 (默认 30)')
    ap.add_argument('--image-prefix', default=None, help='map 内嵌图片名前缀 (默认用文件名)')
    ap.add_argument('--recursive', action='store_true')
    ap.add_argument('--static-only', action='store_true', help='视频只出第一帧静态')
    ap.add_argument('--no-png', action='store_true', help='不写同名主题图标 png')
    a = ap.parse_args(argv)

    files = []
    for x in a.inputs:
        p = Path(x)
        if p.is_dir():
            it = p.rglob('*') if a.recursive else p.glob('*')
            files += [q for q in it if q.suffix.lower() in (IMAGE_EXT | VIDEO_EXT)]
        else:
            files.append(p)

    os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    results = []
    for f in files:
        ext = f.suffix.lower()
        if ext in IMAGE_EXT:
            W, H = pick_target_size(a.aspect, a.size)
            data, im = load_frame(f, (W, H))
            outp = os.path.join(a.out, out_name(f, '_静态.map'))
            st = ddmap.build_theme_map(outp, [data], W, H, a.aspect,
                                       image_prefix=a.image_prefix or f.stem)
            if not a.no_png:
                im.save(os.path.splitext(outp)[0] + '.png')
            results.append(st); print('STATIC ', outp, st['bytes'])
        elif ext in VIDEO_EXT:
            if a.static_only:
                W, H = pick_target_size(a.aspect, a.size)
                fr0, _n0 = video_frames(str(f), a.fps, min(a.seconds, 0.05), (W, H))
                data = fr0[0]; im = Image.frombytes('RGBA', (W, H), data)
                outp = os.path.join(a.out, out_name(f, '_静态.map'))
                st = ddmap.build_theme_map(outp, [data], W, H, a.aspect,
                                           image_prefix=a.image_prefix or f.stem)
                if not a.no_png: im.save(os.path.splitext(outp)[0] + '.png')
                results.append(st); print('STATIC ', outp, st['bytes']); continue
            W, H = pick_target_size(a.aspect, a.size)
            fr, n = video_frames(str(f), a.fps, a.seconds, (W, H))
            if n <= 0: print('WARN empty video frames', f); continue
            n = min(n, a.max_frames)
            fr = fr[:n]
            outp = os.path.join(a.out, out_name(f, '_动态.map'))
            st = ddmap.build_theme_map(outp, fr, W, H, a.aspect, fps=a.fps,
                                       image_prefix=a.image_prefix or f.stem)
            if not a.no_png:
                Image.frombytes('RGBA', (W, H), fr[0]).save(os.path.splitext(outp)[0] + '.png')
            results.append(st); print('DYNAMIC', outp, st['bytes'], 'frames', n)
        else:
            print('SKIP (not image/video):', f)
    print('done in %.1fs, %d map(s)' % (time.time() - t0, len(results)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
