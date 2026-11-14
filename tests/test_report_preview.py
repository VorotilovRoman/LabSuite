import json
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('MPLCONFIGDIR', '/tmp/labsuite-mpl')
os.environ.setdefault('XDG_CONFIG_HOME', '/tmp/labsuite-test-config')
from PIL import Image
from app import reporting
from app.report_html import render_html, export_html
from app.report_sources import report_folders, load_context


class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'полный отчёт с пробелами';self.root.mkdir()
        self.chart=self.root/'графики'/'График PSNR №1.png';self.chart.parent.mkdir()
        Image.new('RGB',(1200,500),'red').save(self.chart)
        self.photo=self.root/'исходное.bmp';Image.new('RGB',(32,24),'blue').save(self.photo)
        (self.root/'измерения.csv').write_text('PSNR;оценка\n30;\n',encoding='utf-8-sig')

    def make_report(self):return reporting.generate_report(self.root,{'student_name':'Тест'},'61')

    def test_html_embeds_both_photo_and_graph_and_is_portable(self):
        report=self.make_report();html=report.with_suffix('.html').read_text()
        self.assertEqual(html.count('data:image/png;base64,'),2)
        self.assertIn('<table>',html)
        self.assertNotIn('ОТЧЕТ.html',report.read_text())
        # Inline images survive after removing the original images.
        from app.report_viewer import ReportPreview
        self.chart.unlink();self.photo.unlink()
        viewer=ReportPreview();viewer.setHtml(html)
        images=self.images(viewer)
        self.assertEqual(len(images),2)
        self.assertTrue(all(not img.isNull() for img in images))
        viewer.close()

    @staticmethod
    def images(viewer):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QTextDocument
        images=[];block=viewer.document().begin()
        while block.isValid():
            iterator=block.begin()
            while not iterator.atEnd():
                fragment=iterator.fragment()
                if fragment.isValid() and fragment.charFormat().isImageFormat():
                    name=fragment.charFormat().toImageFormat().name()
                    images.append(viewer.document().resource(QTextDocument.ResourceType.ImageResource,QUrl(name)))
                iterator+=1
            block=block.next()
        return images

    def test_qt_preview_loads_real_pixels_with_cyrillic_relative_paths(self):
        from app.report_viewer import ReportPreview
        viewer=ReportPreview();viewer.resize(700,600);viewer.show()
        status=viewer.show_report(self.make_report());self.app.processEvents()
        self.assertEqual(status,{'images':2,'missing':[]})
        images=self.images(viewer)
        self.assertEqual({image.pixelColor(0,0).name() for image in images},{'#ff0000','#0000ff'})
        self.assertIn('30',viewer.toPlainText())
        self.assertIn('Тест',viewer.toPlainText())
        viewer.resize(400,600);self.app.processEvents()
        from PySide6.QtGui import QTextDocument
        self.assertGreater(viewer.document().size().height(),600)
        viewer.close()

    def test_missing_image_is_visible_warning(self):
        html,status=render_html('![Нет](missing%20photo.png)',self.root)
        self.assertEqual(status['missing'],['missing%20photo.png'])
        self.assertIn('Изображение недоступно',html)
        self.assertNotIn('<img ',html)

    def test_saved_parent_folder_and_legacy_import(self):
        report=self.make_report()
        self.assertEqual(report_folders(self.tmp.name),[self.root])
        self.assertEqual(report_folders(report),[self.root])
        (self.root/'report_context.json').unlink();report.unlink();report.with_suffix('.html').unlink()
        (self.root/'МАНИФЕСТ.json').write_text(json.dumps({'lab':61,'metadata':{'source':'original.bmp'}}))
        self.assertEqual(load_context(self.root,'61')['config']['imported_metadata']['lab'],61)
        with self.assertRaises(ValueError):load_context(self.root,'65')
        from app.report_viewer import ReportDialog
        dialog=ReportDialog('61',self.root)
        self.assertTrue((self.root/'ОТЧЕТ.md').is_file())
        self.assertEqual(dialog.preview.status['images'],2)
        self.assertTrue(dialog.update_button.isEnabled());dialog.close()

    def test_dialog_opens_existing_report_and_regenerates_without_csv_group(self):
        from app.report_viewer import ReportDialog
        self.make_report()
        dialog=ReportDialog('61',self.tmp.name)
        self.assertFalse(dialog.group_box.isVisible())
        self.assertEqual(dialog.folder,self.root)
        dialog.editors['conclusions'].setPlainText('Новый вывод')
        original=self.chart.read_bytes();dialog.update_report()
        self.assertIn('Новый вывод',(self.root/'ОТЧЕТ.md').read_text())
        self.assertEqual(self.chart.read_bytes(),original)
        self.assertEqual(dialog.preview.status['images'],2)
        dialog.close()

    def test_generated_report_is_not_a_template(self):
        path=self.make_report()
        with self.assertRaisesRegex(ValueError,'готовый отчёт вместо шаблона'):
            reporting.template_for('61',{'report_template':str(path)})

    def test_full_run_automatically_shows_preview(self):
        import time
        from app.ui import Lab61Tab
        from app import lab61
        tab=Lab61Tab();errors=[]
        tab.error=lambda message:errors.append(message)
        tab.report_config=lambda:{'student_name':'Тест','group_results':[]}
        tab.start(lab61.run_all,{'nearest':str(self.photo),'bicubic':str(self.photo),'output':str(self.root/'run')})
        deadline=time.monotonic()+60
        while time.monotonic()<deadline:
            self.app.processEvents()
            if not tab.worker.isRunning() and (getattr(tab,'report_window',None) or errors):break
            time.sleep(.01)
        self.assertFalse(tab.worker.isRunning())
        self.assertIsNotNone(getattr(tab,'report_window',None), str(errors))
        self.assertTrue(tab.report_window.isVisible())
        self.assertGreater(tab.report_window.preview.status['images'],5)
        self.assertEqual(tab.report_window.preview.status['missing'],[])
        self.assertEqual(len(self.images(tab.report_window.preview)),tab.report_window.preview.status['images'])
        tab.report_window.close();tab.close()


if __name__=='__main__':unittest.main()
