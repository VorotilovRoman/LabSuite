"""Locate one saved experiment, without mixing reports from different runs."""
import json
from pathlib import Path


def report_folders(selection):
    root = Path(selection).expanduser().resolve()
    if root.is_file():
        root = root.parent
    if not root.is_dir():
        raise ValueError('Выберите существующую папку результатов или файл отчёта')
    markers = ('report_context.json', 'МАНИФЕСТ.json', 'ОТЧЕТ.md')
    if any((root / marker).is_file() for marker in markers):
        return [root]
    found = {path.parent for marker in markers for path in root.rglob(marker)}
    if found:
        return sorted(found, key=lambda p: str(p))
    if any(root.rglob('*.csv')) or any(root.rglob('*.png')) or (root/'ПРОТОКОЛ_ОТЧЕТА.txt').is_file():
        return [root]
    raise ValueError('В выбранной папке нет сохранённых результатов. Выберите папку полного отчёта, содержащую таблицы и иллюстрации.')


def load_context(folder, lab, defaults=None):
    root = Path(folder)
    context_path = root / 'report_context.json'
    if context_path.is_file():
        context = json.loads(context_path.read_text(encoding='utf-8-sig'))
        if str(context['lab']) != str(lab):
            raise ValueError(f'Эта папка относится к работе {context["lab"]}; откройте соответствующую вкладку')
        return context
    manifest = root / 'МАНИФЕСТ.json'
    metadata = json.loads(manifest.read_text(encoding='utf-8-sig')) if manifest.is_file() else {}
    manifest_lab = str(metadata.get('lab', lab))
    if manifest_lab == '0': manifest_lab = 'FFmpeg'
    if manifest_lab != str(lab):
        raise ValueError(f'Эта папка относится к работе {manifest_lab}')
    return {'lab': str(lab), 'config': {**(defaults or {}), 'imported_metadata': metadata},
            'operation': 'Открытие сохранённых результатов (без повторного расчёта)'}
