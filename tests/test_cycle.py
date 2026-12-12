import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
os.environ.setdefault('XDG_CONFIG_HOME','/tmp/labsuite-cycle-config')
import tempfile
from pathlib import Path
import time
import unittest
from unittest.mock import patch

from PIL import Image
from docx import Document
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox
from app import dsis_cycle as cycle, lab_itu500 as lab, ui, workflow


class GroupCycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        image=self.root/'image.png'
        Image.linear_gradient('L').resize((64,64)).save(image)
        c=ui.ITU500Tab()
        c.settings=QSettings(str(self.root/'session.ini'),QSettings.Format.IniFormat)
        c.settings.setValue('report/student_name','Автор')
        c.settings.setValue('report/student_group','МСИ')
        self.page=workflow.LabWorkspace(c)
        self.page.output.setText(str(self.root))
        c.reference.set(image)
        c.tested.set('')
        c.radius.setValue(3)
        self.errors=[]
        c.error=self.errors.append

    def tearDown(self):
        worker=self.page.controller.worker
        if worker and worker.isRunning():
            worker.wait(30000)
        window=getattr(self.page.controller,'report_window',None)
        if window is not None:
            window.close()
        self.page.close()

    def wait(self):
        deadline=time.monotonic()+30
        while self.page.busy and time.monotonic()<deadline:
            self.app.processEvents()
            time.sleep(.01)
        self.assertFalse(self.page.busy)
        self.assertEqual(self.errors,[])

    def test_invalid_class_lists(self):
        for lines in ('А\nБ', 'А\nБ\n а ', 'А\nБ\nавтор', 'А\nБ\nВ\n'+81*'я'):
            with self.assertRaises(ValueError):
                cycle.roster(lines,'Автор')
        with self.assertRaises(ValueError):
            cycle.roster('А\nБ\nВ','Автор',['Г'])

    def test_pause_resume_then_rebuild(self):
        p=self.page
        observed=[]
        def setup(dialog):
            observed.append((dialog.author.text(),dialog.group.text(),dialog.people.toPlainText()))
            dialog.people.setPlainText('Анна\nБорис\nВера\nГлеб')
            dialog.method.setCurrentIndex(1)
            return 1
        answers=iter([5,4,3,None,2])
        shown=[]
        def show(page,name,number,total,first,external,deck,ref,test):
            self.assertTrue(deck.exists())
            self.assertFalse(external)
            shown.append(name)
            score=next(answers)
            return (score,'встроенный показ DSIS',False) if score else None
        with patch.object(cycle.Setup,'exec',setup),patch.object(cycle,'show_one',show):
            cycle._run(p)
            self.wait()
            report=Path(p.last_result['report'])
            self.assertIn('Цикл не завершён',report.read_text())
            self.assertIn('3 из 4',p.result_status.text())
            self.assertIsNone(getattr(p.controller,'report_window',None))
            cycle._run(p)
            self.wait()
            self.assertEqual(observed[1],('Автор','МСИ','Анна\nБорис\nВера\nГлеб'))
            self.assertIn('Цикл завершён',report.read_text())
            self.assertIn('4 из 4',p.result_status.text())
            preview=p.controller.report_window
            self.assertTrue(preview.isVisible())
            self.assertEqual(preview.report,report)
            self.assertEqual(preview.preview.status['missing'],[])
            preview.close()
            doc=Document(report.with_suffix('.docx'))
            self.assertIn('Цикл завершён',' '.join(x.text for x in doc.paragraphs))
            cycle._run(p)
            self.wait()
            self.assertTrue(p.controller.report_window.isVisible())
        self.assertEqual(shown,['Анна','Борис','Вера','Глеб','Глеб'])
        self.assertEqual(len(lab.journal(p.configuration())),4)
        self.assertAlmostEqual(p.last_result['metrics']['среднее_DSIS'],3.5)

    def test_real_widgets(self):
        p=self.page
        steps=[]
        def drive():
            dialog=self.app.activeModalWidget()
            if isinstance(dialog,cycle.Setup):
                dialog.people.setPlainText('Н1\nН2\nН3')
                dialog.method.setCurrentIndex(1)
                steps.append('start')
                dialog.start.click()
            elif isinstance(dialog,cycle.Turn):
                steps.append('next')
                dialog.begin.click()
            elif isinstance(dialog,ui.TimedDSIS) and dialog.step==1:
                for _ in range(3):dialog.advance()
                steps.append('score')
                dialog.vote_buttons[3].click()
                dialog.advance()
            elif isinstance(dialog,QMessageBox):
                self.errors.append(dialog.text())
                dialog.reject()
        timer=QTimer()
        timer.timeout.connect(drive)
        timer.start(30)
        p.run_button.click()
        timer.stop()
        self.wait()
        self.assertEqual(steps,['start','score','next','score','next','score'])
        self.assertTrue(p.word_path.is_file())
        self.assertEqual(p.log_table.topLevelItemCount(),3)

    def test_f5_voting(self):
        p=self.page
        def setup(dialog):
            dialog.people.setPlainText('Н1\nН2\nН3')
            return 1
        def choose():
            dialog=self.app.activeModalWidget()
            if isinstance(dialog,cycle.Turn):
                if dialog.begin.isVisible():
                    dialog.begin.click()
                elif getattr(dialog,'opened',False):
                    dialog.scores.itemAt(1).widget().click()
        with patch.object(cycle.Setup,'exec',setup), \
             patch.object(cycle.QDesktopServices,'openUrl',return_value=True) as launch:
            timer=QTimer()
            timer.timeout.connect(choose)
            timer.start(30)
            p.run_button.click()
            timer.stop()
            self.wait()
        self.assertEqual(launch.call_count,3)
        self.assertTrue(p.controller.report_window.isVisible())
        self.assertTrue(all(r['вне_интервала_11с']=='не проверено' for r in p.last_result['dsis_rows']))
