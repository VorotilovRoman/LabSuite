import os
from pathlib import Path
import tempfile
import time
import unittest
import numpy as np
from PIL import Image

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
os.environ.setdefault('MPLCONFIGDIR','/tmp/labsuite-mpl')
os.environ.setdefault('XDG_CONFIG_HOME','/tmp/labsuite-test-config')
from PySide6.QtCore import QSettings,Qt
from PySide6.QtWidgets import QApplication
from app import ui,workflow,manual_ops


class GuidedWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.widgets=[]
        self.image=self.root/'image.bmp';self.second=self.root/'second.bmp'
        self.array=np.random.default_rng(42).integers(0,256,(40,40,3),dtype=np.uint8)
        Image.fromarray(self.array).save(self.image);Image.fromarray(255-self.array).save(self.second)

    def tearDown(self):
        for page in self.widgets:
            c=page.controller
            if c.worker and c.worker.isRunning():c.worker.stop();c.worker.wait(30000)
            if getattr(c,'report_window',None):c.report_window.close()
            page.close()

    def page(self,lab):
        cls={61:ui.Lab61Tab,64:ui.Lab64Tab,65:ui.Lab65Tab,'FFmpeg':ui.FFmpegTab,'Audacity':ui.AudacityTab,'ITU500':ui.ITU500Tab}[lab]
        c=cls();c.settings=QSettings(str(self.root/(str(lab)+'.ini')),QSettings.Format.IniFormat)
        page=workflow.LabWorkspace(c);page.output.setText(str(self.root/'output'))
        c.report_config=lambda:{'student_name':'Тест','report_template':'','report_notes':{},'group_results':[]}
        page.errors=[];c.error=lambda message:page.errors.append(message)
        self.widgets.append(page);return page

    def wait(self,page):
        deadline=time.monotonic()+60
        while time.monotonic()<deadline:
            self.app.processEvents()
            if not page.busy and page.controller.worker and not page.controller.worker.isRunning():break
            time.sleep(.01)
        self.assertFalse(page.busy)
        self.assertEqual(page.errors,[])

    def test_every_tab_separates_manual_and_full_operations(self):
        for lab in (61,64,65,'FFmpeg','Audacity','ITU500'):
            with self.subTest(lab=lab):
                p=self.page(lab)
                self.assertTrue(p.auto_mode.isChecked())
                self.assertEqual(p.operation.key,'full')
                self.assertTrue(p.operation_select.isHidden())
                self.assertTrue(p.stop_button.isHidden())
                self.assertTrue(p.report_button.isHidden())
                self.assertFalse(p.guide.plan.isHidden())
                self.assertEqual(p.operation_select.findData('full'),-1)
                p.manual_mode.click()
                self.assertFalse(p.operation_select.isHidden())
                self.assertTrue(p.guide.plan.isHidden())
                self.assertEqual(p.operation_select.count(),len(p.operations)-1)
                for i in range(p.operation_select.count()):
                    p.operation_select.setCurrentIndex(i)
                    self.assertEqual(p.operation.key,p.operation_select.itemData(i))
                    self.assertEqual(p.guide.title.text(),p.operation.title)
                    self.assertTrue(p.operation.key!='full')
                    for key in p.operation.inputs+p.operation.parameters:
                        self.assertEqual(p.fields[key].widget.isHidden(),not p.active(key),key)
                last=p.operation.key
                p.auto_mode.click()
                self.assertEqual(p.operation.key,'full')
                self.assertTrue(p.operation_select.isHidden())
                self.assertTrue(p.param_box.isHidden())
                p.more.click()
                self.assertFalse(p.param_box.isHidden())
                p.manual_mode.click()
                self.assertEqual(p.operation.key,last)
                self.assertIsNone(p.controller.worker)

    def test_auto_dispatch_and_mode_lock(self):
        from unittest.mock import patch
        from app import lab61,lab64,lab65,lab_ffmpeg,lab_audacity
        for lab,backend in [(61,lab61),(64,lab64),(65,lab65),('FFmpeg',lab_ffmpeg),('Audacity',lab_audacity)]:
            with self.subTest(lab=lab):
                p=self.page(lab)
                for k in p.operation.inputs:
                    if p.active(k) and p.fields[k].file:p.fields[k].widget.set(self.image)
                self.assertTrue(p.run_button.isEnabled(),p.validation.text())
                with patch.object(p.controller,'start') as start:
                    p.run_button.click()
                    self.assertIs(start.call_args.args[0],backend.run_all)
                    np.testing.assert_equal(start.call_args.args[1],p.configuration())
                p.set_busy(True)
                self.assertFalse(p.manual_mode.isEnabled())
                self.assertFalse(p.run_button.isEnabled())
                self.assertFalse(p.stop_button.isHidden())
                p.set_busy(False)
                self.assertTrue(p.stop_button.isHidden())
                self.assertTrue(p.manual_mode.isEnabled())

    def test_manual_ratings_refresh_saved_report(self):
        from unittest.mock import patch
        from app import reporting,external_ops as io
        p=self.page(61)
        folder=self.root/'scores'
        io.write_csv(folder/'answers.csv',[{'опыт':'Первый','оценка_качества':''}])
        report=reporting.generate_report(folder,{},61)
        p.completed({'folder':str(folder),'report':str(report)})
        self.assertFalse(p.rating_button.isHidden())
        def enter_score(editor):
            editor.table.item(0,1).setText('4')
            editor._save()
        with patch.object(ui.RatingEditor,'exec',enter_score):
            p.rating_button.click()
        self.assertIn('| Первый | 4 |',report.read_text())
        self.assertIn('Первый',report.with_suffix('.html').read_text())

    def test_standard_quantisation_can_be_restored_without_running(self):
        p=self.page(61);c=p.controller;p.select_operation('single')
        c.qy[:]=100;p.fields['reset_q'].widget.click()
        self.assertTrue(np.array_equal(c.qy,ui.m.QY_STANDARD))
        self.assertIsNone(c.worker)

    def test_switching_operation_hides_old_labels_immediately(self):
        p=self.page(65)
        old=p.input_form.labelForField(p.controller.image)
        old_param=p.param_form.labelForField(p.controller.seed)
        p.select_operation('filter')
        self.assertTrue(old.isHidden());self.assertTrue(old_param.isHidden())
        self.assertEqual(p.input_form.labelForField(p.controller.noisy_input).text(),'Файл, к которому применить фильтр *')
        p.controller.show_data({'Вход':self.array})
        self.assertEqual(p.controller.single_source.itemText(1),'Вход')
        self.assertFalse(p.controller.single_source.model().item(2).isEnabled())

    def test_full_source_does_not_use_hidden_old_prepared_files(self):
        p=self.page(61);c=p.controller
        c.source.set(self.image);c.nearest.set(self.second);c.bicubic.set(self.second)
        cfg=p.configuration()
        self.assertEqual(cfg['source'],str(self.image))
        self.assertNotIn('nearest',cfg);self.assertNotIn('bicubic',cfg)
        p.fields['input_mode'].widget.setCurrentIndex(1)
        cfg=p.configuration();self.assertNotIn('source',cfg)
        self.assertEqual(cfg['bicubic'],str(self.second))
        p.select_operation('single');c.manual_image.set('')
        self.assertFalse(p.run_button.isEnabled())
        with self.assertRaisesRegex(ValueError,'Обрабатываемое'):p.configuration()

    def test_filter_only_uses_explicit_file_and_relevant_parameters(self):
        p=self.page(65);c=p.controller;p.select_operation('filter');c.image.set(self.image)
        self.assertFalse(p.run_button.isEnabled())
        c.noisy_input.set(self.second);c.filter.setCurrentText('Медианный')
        cfg=p.configuration();self.assertEqual(cfg['input'],str(self.second))
        self.assertNotIn('sigma',cfg);self.assertNotIn('threshold',cfg);self.assertNotIn('kernel',cfg)
        self.assertFalse(p.active('sigma'));self.assertFalse(p.active('threshold'))
        c.filter.setCurrentText('Гауссов');c.sigma.setValue(2.5)
        self.assertEqual(p.configuration()['sigma'],2.5)
        c.filter.setCurrentText('Адаптивный')
        self.assertFalse(p.active('auto_noise_sigma'));self.assertTrue(p.active('sigma_noise'))
        p.fields['reference_optional'].widget.set(self.image)
        self.assertTrue(p.active('auto_noise_sigma'));self.assertFalse(p.active('sigma_noise'))

    def test_enum_labels_are_readable_but_send_backend_values(self):
        p=self.page(65);c=p.controller;p.select_operation('noise');c.image.set(self.image)
        self.assertEqual(p.value('noise'),'gaussian')
        self.assertIn('Гауссов',c.noise.currentText())
        self.assertEqual(p.configuration()['noise_type'],'gaussian')
        c.noise.setCurrentIndex(2)
        self.assertEqual(p.configuration()['noise_type'],'none')
        self.assertFalse(p.active('noise_val'));self.assertFalse(p.active('seed'))

    def test_single_transform_excludes_quantisation_in_lossless_mode(self):
        p=self.page(64);c=p.controller;p.select_operation('single');c.image.set(self.image)
        c.transform.setCurrentText('Адамар')
        self.assertEqual([c.block.itemText(i) for i in range(c.block.count())],['4'])
        c.lossless.setChecked(True);cfg=p.configuration()
        self.assertNotIn('quant',cfg);self.assertNotIn('scale',cfg)
        c.use_mask.setChecked(True);c.mask[0,0]=0
        self.assertEqual(p.configuration()['mask'][0,0],0)
        p.select_operation('crop');p.fields['crop_side'].widget.setValue(10)
        self.assertEqual(p.configuration()['width'],10)

    def test_itu_ready_image_hides_unused_distortion_controls(self):
        p=self.page('ITU500');c=p.controller;c.reference.set(self.image)
        self.assertTrue(p.active('radius'));self.assertFalse(p.active('quality'))
        c.tested.set(self.second);cfg=p.configuration()
        self.assertNotIn('radius',cfg);self.assertNotIn('distortion',cfg)
        self.assertFalse(p.active('distortion'))
        p.select_operation('present');c.observer.setText('Н1')
        self.assertEqual(p.configuration()['observer'],'Н1')
        p.select_operation('manual_vote');self.assertFalse(p.run_button.isEnabled())
        p.fields["score"].widget.setCurrentIndex(2)
        p.fields['confirmed'].widget.setChecked(True)
        self.assertTrue(p.run_button.isEnabled())

    def test_dsis_manual_workflow(self):
        page=self.page('ITU500')
        page.controller.reference.set(self.image)
        page.select_operation('manual_vote')
        page.controller.observer.setText('Н1')
        page.fields['confirmed'].widget.setChecked(True)
        self.assertFalse(page.run_button.isEnabled())
        page.fields['score'].widget.setCurrentIndex(3)
        self.assertFalse(page.fields['confirmed'].widget.isChecked())
        page.fields['confirmed'].widget.setChecked(True)
        page.execute()
        self.wait(page)
        self.assertEqual(page.log_table.topLevelItemCount(),1)
        self.assertEqual(page.controller.observer.text(),'Н2')
        self.assertTrue(page.ppt_button.isEnabled())
        self.assertFalse(page.run_button.isEnabled())
        self.assertFalse(page.fields['confirmed'].widget.isChecked())
        self.assertEqual(page.fields['score'].widget.currentIndex(),0)
        page.controller.radius.setValue(3)
        self.assertFalse(page.ppt_button.isEnabled())
        self.assertEqual(page.log_table.topLevelItemCount(),0)

    def test_dsis_defaults_and_custom_conditions(self):
        p=self.page('ITU500')
        self.assertEqual(p.operation.key,'full')
        p.manual_mode.click()
        self.assertEqual(p.operation.key,'present')
        p.controller.reference.set(self.image)
        cfg=p.configuration()
        self.assertEqual(cfg['observer'],'Н1')
        self.assertIn('40×40',cfg['origin'])
        self.assertIn('image.bmp',cfg['origin'])
        self.assertIn('%',cfg['display'])
        self.assertIn('60 см',cfg['distance'])
        self.assertTrue(p.run_button.isEnabled())
        light=p.fields['lighting'].widget
        self.assertGreater(light.count(),3)
        light.setEditText('Настольная лампа')
        self.assertEqual(p.configuration()['lighting'],'Настольная лампа')
        p.controller.reference.set(self.second)
        self.assertIn('second.bmp',p.configuration()['origin'])

    def test_dsis_two_clicks_then_close_and_delete(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QMessageBox
        from unittest.mock import patch
        from app import lab_itu500
        p=self.page('ITU500')
        p.controller.reference.set(self.image)
        p.manual_mode.click()
        steps=[]
        def evaluate():
            dialog=p.findChild(ui.TimedDSIS)
            steps.append(dialog.step)
            for _ in range(3):dialog.advance()
            dialog.vote_buttons[4].click()
            dialog.advance()
        QTimer.singleShot(100,evaluate)
        p.run_button.click()
        self.wait(p)
        self.assertEqual(steps,[1])
        self.assertEqual(p.controller.observer.text(),'Н2')
        self.assertTrue(p.log_table.isHidden())
        first=p.session_folder
        report=p.word_path
        self.assertTrue(report.exists())
        p.close_session.trigger()
        self.assertTrue(report.exists())
        self.assertFalse(p.controller.reference.path())
        self.assertIsNone(p.last_result)
        self.assertEqual(p.log_table.topLevelItemCount(),0)
        self.assertEqual(p.controller.observer.text(),'Н1')
        p.controller.reference.set(self.image)
        self.assertNotEqual(first,p.session_folder)
        p.select_operation('stats')
        p.execute()
        self.wait(p)
        self.assertEqual(lab_itu500.journal(p.configuration()),[])
        second=p.session_folder
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No):
            p.delete_session.trigger()
        self.assertTrue(second.exists())
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes), \
             patch.object(QMessageBox,'warning') as warning, \
             patch('app.dsis_session.QFile') as file:
            p.delete_session.trigger()
            warning.assert_not_called()
            file.assert_called_once_with(str(second))
            file.return_value.moveToTrash.assert_called_once()
        self.assertNotEqual(second,p.session_folder)
        self.assertTrue(report.exists())
        self.assertTrue(self.image.exists())

    def test_dsis_protect_unmanaged_folder(self):
        from app import dsis_session
        p=self.page('ITU500')
        with self.assertRaises(ValueError):
            dsis_session.remove_session(self.root,p.session_id,[])
        dsis_session.ensure_session(p.session_folder,p.session_id)
        with self.assertRaises(ValueError):
            dsis_session.remove_session(p.session_folder,p.session_id,[p.session_folder/'input.png'])
        self.assertTrue(self.image.exists())

    def test_dsis_timed_vote_is_final(self):
        dialog=ui.TimedDSIS(self.array,255-self.array)
        dialog.vote(5)
        self.assertIsNone(dialog.score)
        dialog.begin()
        for interval in (10000,3000,10000):
            self.assertEqual(dialog.timer.interval(),interval)
            dialog.advance()
        self.assertEqual(dialog.timer.interval(),11000)
        dialog.vote(3)
        dialog.vote(5)
        self.assertEqual(dialog.score,3)
        dialog.advance()
        self.assertTrue(dialog.result())

    def test_video_single_uses_selected_codec_not_hidden_checkboxes(self):
        p=self.page('FFmpeg');c=p.controller;p.select_operation('single');c.video.set(self.image)
        for check in c.codec_checks.values():check.setChecked(False)
        c.codec.setCurrentText('H.264');cfg=p.configuration()
        self.assertEqual(cfg['codecs'],['H.264']);self.assertEqual(cfg['codec'],'H.264')
        self.assertNotIn('multipliers',cfg)
        p.select_operation('check');self.assertEqual(set(p.configuration()),{'ffmpeg','ffprobe','output'})

    def test_audio_full_requires_both_sources_and_resample_ignores_codec(self):
        p=self.page('Audacity');c=p.controller
        self.assertFalse(p.run_button.isEnabled())
        p.select_operation('resample');c.music.set('');c.use_noise.setChecked(True)
        self.assertTrue(p.run_button.isEnabled())
        cfg=p.configuration();self.assertEqual(cfg['mode'],'resample');self.assertNotIn('codec',cfg)
        c.use_noise.setChecked(False);self.assertFalse(p.run_button.isEnabled())

    def test_coordinate_selection_uses_exact_requested_pixels(self):
        result=manual_ops.calculate_spectrum({'input':str(self.image),'block':4,'x':1,'y':2,'output':str(self.root/'spectrum')})
        from app.external_ops import read_csv
        rows=read_csv(Path(result['folder'])/'блок_пространственные_отсчеты.csv')
        gray=ui.m.luminance(self.array)
        self.assertAlmostEqual(float(rows[0]['j=0']),gray[2,1],places=4)
        self.assertNotAlmostEqual(float(rows[0]['j=0']),gray[0,0],places=3)

    def test_parameter_change_changes_real_computation_and_keeps_input(self):
        p=self.page(61);c=p.controller;p.select_operation('single');c.manual_image.set(self.image)
        c.scale_y.setValue(.1);c.scale_c.setValue(.1);p.execute();self.assertTrue(p.busy)
        self.assertFalse(p.form_panel.isEnabled());self.wait(p)
        first=p.last_result['metrics']['mse']
        self.assertEqual(c.manual_image.path(),str(self.image))
        self.assertTrue(p.result_status.text().startswith('Готово'))
        c.scale_y.setValue(20);c.scale_c.setValue(20)
        self.assertIn('Настройки изменены',p.result_status.text())
        p.execute();self.wait(p)
        self.assertGreater(p.last_result['metrics']['mse'],first)
        self.assertTrue(p.report_button.isEnabled());self.assertGreater(p.files.topLevelItemCount(),0)

    def test_full_run_shows_files_and_report_then_explicitly_reuses_output(self):
        p=self.page(61);c=p.controller;c.source.set(self.image);p.execute();self.wait(p)
        self.assertIsNotNone(p.last_result);self.assertTrue(c.report_window.isVisible())
        self.assertGreater(p.files.topLevelItemCount(),10)
        self.assertTrue(Path(p.last_result['bicubic']).is_file())
        self.assertEqual(Path(p.last_result['bicubic']).parent.name,'исходные')
        self.assertEqual(p.result_status.text().split('.')[0],'Готово')
        self.assertTrue(Path(p.last_result['report']).with_suffix('.html').is_file())
        p.select_operation('single');self.assertFalse(p.use_file.isEnabled())
        chosen=next(p.files.topLevelItem(i) for i in range(p.files.topLevelItemCount()) if p.files.topLevelItem(i).text(0).endswith('.bmp'))
        p.files.setCurrentItem(chosen);self.assertTrue(p.use_file.isEnabled())
        path=chosen.data(0,Qt.ItemDataRole.UserRole);p.use_selected_file()
        self.assertEqual(c.manual_image.path(),path)
        self.assertEqual(p.configuration()['image'],path)

    def test_cross_lab_transfer_is_explicit_and_does_not_start_computation(self):
        from unittest.mock import patch
        window=ui.MainWindow()
        try:
            source=window.workspaces[0];target=window.workspaces[1];target.select_operation('full')
            def select(parent,title,prompt,items,index,editable):
                return next(label for label in items if '64' in label and 'Основное' in label),True
            with patch.object(ui.QInputDialog,'getItem',side_effect=select):
                window.transfer_result(source,str(self.image))
            self.assertEqual(window.tabs.currentIndex(),1)
            self.assertEqual(target.controller.image.path(),str(self.image))
            self.assertIsNone(target.controller.worker)
        finally:window.close()

    def test_workflow_state_restores_semantic_enum_values(self):
        p=self.page(65);p.select_operation('noise');p.controller.image.set(self.image)
        p.controller.noise.setCurrentIndex(1);p.save_state()
        c=ui.Lab65Tab();c.settings=p.controller.settings
        restored=workflow.LabWorkspace(c);self.widgets.append(restored);restored.errors=[]
        self.assertEqual(restored.operation.key,'noise');self.assertEqual(restored.value('noise'),'impulse')
        self.assertEqual(restored.value('image'),str(self.image))


if __name__=='__main__':unittest.main()
