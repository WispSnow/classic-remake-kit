"""Pixel-art anchor for the plugin icon: a 32x32 cyan crystal, plus the Qwen input."""
from PIL import Image, ImageFilter

N = 32
BG = (22, 28, 64)
PAL = {
    "O": (10, 14, 40),     # outline
    "S": (8, 52, 78),      # deep shadow
    "D": (14, 96, 128),    # dark face
    "M": (31, 166, 196),   # mid face
    "L": (111, 227, 240),  # lit face
    "W": (232, 253, 255),  # highlight
}

def half_width(py):
    if 2 <= py < 10:
        return 7.0 * (py - 2) / 8
    if 10 <= py <= 22:
        return 7.0
    if 22 < py <= 30:
        return 7.0 * (30 - py) / 8
    return -1

def inside(x, y):
    px, py = x + 0.5, y + 0.5
    return abs(px - 16) <= half_width(py)

def facet(x, y):
    px, py = x + 0.5, y + 0.5
    dx = px - 16
    third = half_width(py) / 3 if half_width(py) > 0 else 1
    col = 0 if dx < -third else (2 if dx > third else 1)
    if py < 10:
        return ["W", "L", "M"][col]
    if py > 22:
        return ["M", "D", "S"][col]
    return ["L", "M", "D"][col]

grid = [[None] * N for _ in range(N)]
for y in range(N):
    for x in range(N):
        if inside(x, y):
            grid[y][x] = facet(x, y)
for y in range(N):
    for x in range(N):
        if grid[y][x] and any(
            not (0 <= x + dx < N and 0 <= y + dy < N) or not inside(x + dx, y + dy)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
        ):
            grid[y][x] = "O"
# a highlight streak on the centre face, and two sparkles
for y in range(12, 19):
    if grid[y][15] == "M":
        grid[y][15] = "W" if y < 15 else "L"
for cx, cy in ((6, 7), (25, 25)):
    for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
        grid[cy + dy][cx + dx] = "W" if (dx, dy) == (0, 0) else "L"

sprite = Image.new("RGBA", (N, N), (0, 0, 0, 0))
for y in range(N):
    for x in range(N):
        if grid[y][x]:
            sprite.putpixel((x, y), PAL[grid[y][x]] + (255,))
sprite.save("crystal32.png")

flat = Image.new("RGB", (N, N), BG)
flat.paste(sprite, (0, 0), sprite)
flat.resize((1024, 1024), Image.NEAREST).save("anchor_nearest_1024.png")

def scale2x(img):
    w, h = img.size
    src = img.load()
    out = Image.new(img.mode, (w * 2, h * 2))
    dst = out.load()
    for y in range(h):
        for x in range(w):
            p = src[x, y]
            a = src[x, max(y - 1, 0)]; b = src[min(x + 1, w - 1), y]
            c = src[max(x - 1, 0), y]; d = src[x, min(y + 1, h - 1)]
            e0 = c if (c == a and c != d and a != b) else p
            e1 = a if (a == b and a != c and b != d) else p
            e2 = c if (d == c and d != b and c != a) else p
            e3 = b if (b == d and b != a and d != c) else p
            dst[2 * x, 2 * y] = e0; dst[2 * x + 1, 2 * y] = e1
            dst[2 * x, 2 * y + 1] = e2; dst[2 * x + 1, 2 * y + 1] = e3
    return out

epx = scale2x(scale2x(flat))  # 128 px
prepared = epx.resize((1024, 1024), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.55 * 32 * 0.5))
prepared.save("qwen_input_1024.png")
print("ok")
