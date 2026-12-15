"""Create a new, isolated sample folder and print its absolute path."""
from pathlib import Path
from uuid import uuid4

from PIL import Image

if __name__ == "__main__":
    folder = Path.cwd() / "samples" / uuid4().hex
    folder.mkdir(parents=True)
    Image.new("RGB", (400, 300), "navy").save(folder / "plain.jpg")
    Image.new("RGB", (1920, 1080), "white").save(folder / "Screenshot_1.png")
    Image.new("RGB", (300, 200), "green").save(folder / "Screenshot_uncertain.png")
    (folder / "corrupt.jpg").write_bytes(b"invalid image")
    print(folder)
