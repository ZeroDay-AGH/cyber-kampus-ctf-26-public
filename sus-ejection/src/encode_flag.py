from PIL import Image, ImageDraw, ImageFont
import numpy as np

SOURCE = "amogus.jpg"
OUTPUT = "final.jpg"
FLAG = "zeroday{kinda_sus_isnt_it?}"

# W razie potrzeby zmień rozmiar czcionki.
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_SIZE = 50

image = Image.open(SOURCE).convert("RGB")
pixels = np.asarray(image, dtype=np.int16)
height, width, _ = pixels.shape

# Maska tekstu: białe piksele wskazują, gdzie są litery.
mask_image = Image.new("L", (width, height), 0)
draw = ImageDraw.Draw(mask_image)
font = ImageFont.truetype(FONT_PATH, FONT_SIZE)

# Wyśrodkuj tekst.
box = draw.textbbox((0, 0), FLAG, font=font)
text_width = box[2] - box[0]
text_height = box[3] - box[1]
x = (width - text_width) // 2
y = (height - text_height) // 2 - 50
draw.text((x, y), FLAG, font=font, fill=255)

mask = np.asarray(mask_image) > 0

# Delikatny szum w tle, wyraźnie mocniejszy w literach.
rng = np.random.default_rng(42)
amplitudes = np.where(mask, 18, 2)
noise = rng.integers(-amplitudes, amplitudes + 1, size=(height, width))[..., None]

result = np.clip(pixels + noise, 0, 255).astype(np.uint8)
Image.fromarray(result, "RGB").save(
    OUTPUT, "JPEG", quality=100, subsampling=0
)

print(f"Zapisano obraz z ukrytym napisem: {OUTPUT}")

