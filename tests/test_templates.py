"""Contracts for lab-specific templates and compatibility with user templates."""
import json
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('MPLCONFIGDIR', '/tmp/labsuite-mpl')
os.environ.setdefault('XDG_CONFIG_HOME', '/tmp/labsuite-test-config')
from app import reporting
from app.report_layout import group_results


class LabTemplates(unittest.TestCase):
    def test_every_builtin_inserts_current_data_once(self):
        numbers={'61':'61','64':'64','65':'65','FFmpeg':'1','Audacity':'2','ITU500':'3'}
        for lab, number in numbers.items():
            with self.subTest(lab=lab), tempfile.TemporaryDirectory() as directory:
                root=Path(directory)
                (root/'current.csv').write_text('метрика;значение\nтекущее_измерение;12.34567\n',encoding='utf-8-sig')
                (root/'ПРОТОКОЛ_ОТЧЕТА.txt').write_text('Протокол_этого_запуска',encoding='utf-8')
                cfg={'student_name':'Студент Тестовый','student_group':'Тест-42',
                     'report_notes':{'conclusions':'Вывод_этого_запуска'},'home_variant':2}
                report=reporting.generate_report(root,cfg,lab).read_text(encoding='utf-8')
                self.assertIn('работе №'+number,report)
                self.assertIn('Студент Тестовый',report)
                self.assertIn('Тест-42',report)
                self.assertEqual(report.count('текущее_измерение'),1)
                self.assertEqual(report.count('Протокол_этого_запуска'),1)
                self.assertEqual(report.count('Вывод_этого_запуска'),1)
                self.assertNotIn('Воротилов Роман Юрьевич',report)
                self.assertNotIn('Группы МСИ 2431',report)
                self.assertNotIn('Домашнее задание — вариант 4',report)
                self.assertNotIn('{{',report)
                self.assertIn('Контрольные вопросы',report) if lab!='65' else self.assertIn('контрольные вопросы',report)
                context=json.loads((root/'report_context.json').read_text())
                self.assertEqual(context['config']['home_variant'],2)

    def test_grouping_keeps_all_assets_including_unrecognised(self):
        artifacts=[('таблицы/61_Б_цветовые_форматы.csv','UNIQUE_COLOR'),
                   ('В_масштабы/test.png','UNIQUE_SCALE'),('new_operation.csv','UNIQUE_UNKNOWN')]
        grouped=group_results('61',artifacts)
        for _,content in artifacts:self.assertEqual(grouped.count(content),1)
        self.assertIn('Прочие результаты',grouped)
        self.assertLess(grouped.index('UNIQUE_COLOR'),grouped.index('UNIQUE_SCALE'))
        self.assertIn('файлов этой серии нет',grouped)

    def test_custom_structured_template_does_not_append_duplicate_body(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);template=root/'custom.md'
            template.write_text('# Свой отчёт\n{{student_name}}\n{{protocol}}\n{{results}}\n{{files}}')
            (root/'input.csv').write_text('x;y\ncustom_value;5\n')
            output=reporting.generate_report(root,{'report_template':str(template),'student_name':'Имя'},'61').read_text()
            self.assertIn('# Свой отчёт',output)
            self.assertEqual(output.count('custom_value'),1)
            self.assertNotIn('## 1. Цель и задачи',output)

    def test_default_and_override_resolution(self):
        for lab,path in reporting.BUILTIN_TEMPLATES.items():
            self.assertTrue(path.is_file())
            self.assertEqual(reporting.template_for(lab,{'report_template':''}),path)
            self.assertEqual(reporting.template_for(lab,{'report_template':'custom.md'}),Path('custom.md'))
        self.assertEqual(reporting.template_for('unknown'),reporting.DEFAULT_TEMPLATE)

    def test_gui_remembers_templates_per_lab(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication
        from app.ui import MainWindow
        app=QApplication.instance() or QApplication([])
        settings=QSettings('StudyTools','LabSuite_61_64_65')
        keys=('report/templates/61','report/templates/64','report/report_template')
        previous={k:settings.value(k,None) for k in keys}
        window=None
        try:
            for key in keys:settings.remove(key)
            window=MainWindow()
            self.assertIn('lab61.md',window.template_picker.input.placeholderText())
            window.template_picker.set('my61.md')
            window.tabs.setCurrentIndex(1)
            self.assertEqual(window.template_picker.path(),'')
            self.assertIn('lab64.md',window.template_picker.input.placeholderText())
            window.template_picker.set('my64.md')
            self.assertEqual(window.labs[0].report_config()['report_template'],'my61.md')
            self.assertEqual(window.labs[1].report_config()['report_template'],'my64.md')
            window.tabs.setCurrentIndex(0)
            self.assertEqual(window.template_picker.path(),'my61.md')
            window.template_picker.set('')
            self.assertEqual(window.labs[0].report_config()['report_template'],'')
            self.assertEqual(window.labs[1].report_config()['report_template'],'my64.md')
        finally:
            if window:window.close()
            for key,value in previous.items():
                if value is None:settings.remove(key)
                else:settings.setValue(key,value)


if __name__=='__main__':unittest.main()
