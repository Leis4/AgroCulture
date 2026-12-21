from pathlib import Path
import base64
p=Path(__file__).parent
s=(p/'app.html').read_text(); s=s.replace('ART_DATA','data:image/jpeg;base64,'+base64.b64encode((p/'field-art.jpg').read_bytes()).decode()).replace('LOGO_DATA','data:image/jpeg;base64,'+base64.b64encode((p/'logo.jpg').read_bytes()).decode()).replace('MODEL_DATA',(p/'model.json').read_text());(p/'FiduceAgro.html').write_text(s)
