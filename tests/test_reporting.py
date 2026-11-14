import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('MPLCONFIGDIR', '/tmp/labsuite-mpl')
os.environ.setdefault('XDG_CONFIG_HOME', '/tmp/labsuite-test-config')
from app import reporting


class Reports(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)

    def test_custom_template_and_escape(self):
        template=self.root/'custom.md';template.write_text('{{student_name}} / {{student_group}} / {{body}}')
        (self.root/'test.csv').write_text('параметр;оценка\na|b;\n',encoding='utf-8-sig')
        report=reporting.generate_report(self.root,{'student_name':'Иван <тест>','student_group':'Г1','report_template':str(template)},'61')
        content=report.read_text()
        self.assertIn('Иван &lt;тест&gt; / Г1',content)
        self.assertIn('a&#124;b',content)
        self.assertIn('| — |',content)
        self.assertNotIn('{{',content)

    def test_unknown_template_fails_before_computation(self):
        template=self.root/'bad.md';template.write_text('{{unknown}}')
        with self.assertRaisesRegex(ValueError,'unknown'):
            reporting.run_with_report(lambda *a: self.fail('must not run'),{'report_template':str(template)},'61')

    def test_runs_isolated_refresh_keeps_artifacts(self):
        def operation(cfg,progress,cancel):
            root=Path(cfg['output']);root.mkdir(parents=True)
            (root/'measure.csv').write_text('PSNR;оценка\n30;\n')
            return {'folder':str(root)}
        cfg={'output':str(self.root),'student_name':'Тест'}
        a=reporting.run_with_report(operation,cfg,'65');b=reporting.run_with_report(operation,cfg,'65')
        self.assertNotEqual(a['folder'],b['folder'])
        csv=Path(a['folder'])/'measure.csv';csv.write_text('PSNR;оценка\n30;4\n')
        reporting.generate_report(a['folder'],{**cfg,'report_notes':{'conclusions':'Мой вывод'}},'65')
        report=Path(a['report']).read_text()
        self.assertIn('| 30 | 4 |',report);self.assertIn('Мой вывод',report)
        self.assertEqual(csv.read_text(),'PSNR;оценка\n30;4\n')

    def test_view_does_not_write_into_input_directory(self):
        source=self.root/'source';source.mkdir()
        def view(cfg,progress,cancel):return {'folder':str(source)}
        result=reporting.run_with_report(view,{'output':str(self.root/'output')},'61')
        self.assertNotIn('report',result)
        self.assertEqual(list(source.iterdir()),[])

    def test_cli_refresh_report(self):
        import sys
        reporting.generate_report(self.root,{'student_name':'До изменения'},'65')
        subprocess.run([sys.executable,'batch.py','--lab','65','--refresh-report',str(self.root),
                        '--student-name','После изменения','--student-group','Г2'],check=True,capture_output=True,text=True)
        content=(self.root/'ОТЧЕТ.md').read_text()
        self.assertIn('После изменения',content);self.assertIn('Г2',content)

    def test_group_csv(self):
        from app.group_results import combine
        source=self.root/'source.csv'
        source.write_text('кодек;разрешение;PSNR_дБ;статус\nH.264;1280x720;30;OK\nH.264;1280x720;34;OK\nH.264;1280x720;0;ОШИБКА\n')
        another=self.root/'member2.csv'
        another.write_text('кодек;разрешение;PSNR_дБ;статус\nH.264;1280x720;32;OK\n')
        combine([source,another],self.root/'group')
        self.assertIn('32',(self.root/'group/группа_сводка.csv').read_text(encoding='utf-8-sig'))
        self.assertIn('ОШИБКА',source.read_text())

    def test_gui_six_tabs_and_reporting(self):
        from PySide6.QtWidgets import QApplication
        from app.ui import MainWindow, RatingEditor
        app=QApplication.instance() or QApplication([])
        window=MainWindow();self.assertEqual(window.tabs.count(),6)
        self.assertIn('student_name',window.labs[0].report_config());window.close()
        (self.root/'audio.csv').write_text('оценка_на_слух;повторная_оценка_на_слух\n;\n')
        dialog=RatingEditor(self.root)
        from PySide6.QtCore import Qt
        self.assertTrue(dialog.table.item(0,0).flags() & Qt.ItemFlag.ItemIsEditable)
        dialog.close()


class Workflows(unittest.TestCase):
    def test_six_workflows(self):
        from PIL import Image
        import numpy as np
        import soundfile as sf
        from app import lab61,lab64,lab65,lab_audacity,lab_itu500,lab_ffmpeg
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);image=root/'input.bmp'
            rng=np.random.default_rng(42)
            Image.fromarray(rng.integers(0,256,(32,32,3),dtype=np.uint8)).save(image)
            music=root/'music.wav';rate=44100
            sf.write(music,np.sin(2*np.pi*440*np.arange(rate//2)/rate)*.1,rate,subtype='PCM_16')
            source=root/'source.mkv'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=64x64:rate=5:duration=0.4','-c:v','ffv1',str(source)],check=True)
            configs=[('61',lab61.run_all,{'nearest':str(image),'bicubic':str(image)}),
                     ('64',lab64.run_all,{'image':str(image),'image2':str(image),'a':4,'b':7,'timing_repeats':10}),
                     ('65',lab65.run_all,{'image':str(image),'home_variant':1}),
                     ('Audacity',lab_audacity.run_all,{'music':str(music),'duration':.5,'codec_rate':44100}),
                     ('ITU500',lab_itu500.run_all,{'reference':str(image)}),
                     ('FFmpeg',lab_ffmpeg.run_all,{'source':str(source),'allow_small_source':True,'codecs':['H.264'],
                       'resolutions':[(64,64)],'bitrate_resolutions':[(64,64)],'multipliers':[1.0],'bitrate_bps':100000})]
            for lab,fn,cfg in configs:
                with self.subTest(lab=lab):
                    if lab=='ITU500':
                        cfg['output']=str(root/lab)
                        for observer,score in [('Н1',4),('Н2',3),('Н3',5)]:lab_itu500.record_vote(cfg,observer,score)
                    result=reporting.run_with_report(fn,{**cfg,'output':str(root/lab),'student_name':'Тестовый студент','student_group':'Г1'},lab)
                    report=Path(result['report']).read_text()
                    self.assertIn('Тестовый студент',report)
                    self.assertIn('## 5.',report)
                    html=Path(result['report']).with_suffix('.html').read_text()
                    self.assertIn('data:image/png;base64,',html)
                    self.assertTrue(list(Path(result['folder']).rglob('*.csv')))
                    if lab=='Audacity':self.assertEqual(result['metrics']['ошибок'],0)
                    if lab=='ITU500':
                        self.assertEqual(result['metrics']['наблюдателей'],3)
                        with zipfile.ZipFile(Path(result['folder'])/'DSIS_I.pptx') as z:
                            for i,ms in enumerate([10000,3000,10000,11000],1):
                                self.assertIn(f'advTm="{ms}"',z.read(f'ppt/slides/slide{i}.xml').decode())
                    if lab=='FFmpeg':
                        from app.external_ops import read_csv
                        tables=list(Path(result['folder']).rglob('*.csv'))
                        measured=[r for p in tables for r in read_csv(p) if r.get('статус')=='OK']
                        self.assertTrue(measured,'no successful FFmpeg measurements')


if __name__=='__main__':unittest.main()
