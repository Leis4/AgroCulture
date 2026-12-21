from PIL import Image
from pathlib import Path
import sys
src=sys.argv[1]; out=Path(sys.argv[2]); out.mkdir(parents=True,exist_ok=True)
im=Image.open(src).convert("RGBA")
side=max(im.size); canvas=Image.new("RGBA",(side,side),(0,0,0,0))
canvas.paste(im,((side-im.width)//2,(side-im.height)//2))
canvas.resize((256,256),Image.LANCZOS).save(out/"icon.png")
canvas.save(out/"icon.ico",format="ICO",sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
print("icons ok", im.size)
