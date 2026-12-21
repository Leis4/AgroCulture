"""Сборка автономного HTML Fiduce Agro из app.html, изображений и model.json.

Результат: fiduce-agro/FiduceAgro.html и синхронная копия для Android-проекта.
"""
from pathlib import Path
import base64

p = Path(__file__).parent
s = (p / 'app.html').read_text(encoding='utf-8')
s = s.replace('ART_DATA', 'data:image/jpeg;base64,' + base64.b64encode((p / 'field-art.jpg').read_bytes()).decode())
s = s.replace('LOGO_DATA', 'data:image/jpeg;base64,' + base64.b64encode((p / 'logo.jpg').read_bytes()).decode())
s = s.replace('MODEL_DATA', (p / 'model.json').read_text(encoding='utf-8'))
kb = (p.parent / 'knowledge' / 'knowledge_base.json').read_text(encoding='utf-8').strip()
s = s.replace('KB_DATA', kb)
out = p / 'FiduceAgro.html'
out.write_text(s, encoding='utf-8', newline='\n')
android = p / 'android-standard' / 'app' / 'src' / 'main' / 'assets' / 'index.html'
android.write_text(s, encoding='utf-8', newline='\n')
print('Packed', out.name, 'and synced Android asset')
