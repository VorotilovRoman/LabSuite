"""Visible fields and exact configuration of each guided operation."""
from PySide6.QtWidgets import QLineEdit,QComboBox,QPushButton,QCheckBox,QSpinBox
from . import lab61,lab64,lab65,lab_ffmpeg,lab_audacity,lab_itu500,manual_ops
from . import workflow_actions as actions
from .workflow import numbers


def define_operations(w):
    c=w.controller;v=w.value;f=w.field;add=w.add
    def matrix(key,title,attr,binary=False):
        button=QPushButton(title)
        def edit():
            from .ui import MatrixDialog
            dialog=MatrixDialog(getattr(c,attr),title,binary,w)
            if dialog.exec()==dialog.DialogCode.Accepted:
                setattr(c,attr,dialog.get());w.changed()
        button.clicked.connect(edit);f(key,title,widget=button)
    def subset(*keys):return {key:v(key) for key in keys}
    def full64():
        cfg={'image':v('image'),'image2':v('image2'),'image_352':v('image_352'),
             'scales':numbers(v('scales')),'timing_repeats':v('repeats')}
        if v('a')>=0 and v('b')>=0:cfg.update(a=v('a'),b=v('b'))
        if (v('a')<0)!=(v('b')<0):raise ValueError('Укажите обе цифры билета или оставьте обе незаданными')
        if len(cfg['scales'])!=5:raise ValueError('Для полного отчёта нужно пять множителей квантования')
        if v('batch_custom_quant'):cfg['base_quant']=c.quant.copy()
        return cfg
    if c.lab==61:
        mode=QComboBox();mode.addItems(['Из крупного исходника','Из готовых Nearest и Bicubic'])
        f('input_mode','Подготовка исходных данных',widget=mode)
        f('source','Крупное исходное изображение',True,lambda:v('input_mode')=='Из крупного исходника')
        f('nearest','Nearest: для серии А',True,lambda:v('input_mode')!='Из крупного исходника')
        f('bicubic','Bicubic: для серий Б–Г',True,lambda:v('input_mode')!='Из крупного исходника')
        f('factor','Уменьшение каждой стороны',when=lambda:v('input_mode')=='Из крупного исходника')
        f('manual_image','Обрабатываемое изображение',True);f('compare_second','Сравниваемое изображение',True)
        f('mode','Субдискретизация цветности');f('chroma','Метод прореживания цветности')
        w.fields['chroma'].when=lambda:w.operation.key=='full' or v('mode')!='4:4:4'
        f('scale_y','Множитель Q яркости');f('scale_c','Множитель Q цветности')
        f('resize_method','Интерполяция');f('resize_width','Ширина, px (0 — по масштабу)');f('resize_height','Высота, px (0 — по масштабу)')
        f('jpeg_quality','Качество JPEG, 1–100')
        matrix('qy_edit','Изменить матрицу квантования Q яркости','qy');matrix('qc_edit','Изменить матрицу квантования Q цветности','qc')
        reset=QPushButton('Вернуть стандартные матрицы Q')
        reset.clicked.connect(c.reset_q);reset.clicked.connect(w.changed);f('reset_q','Стандартные настройки матриц',widget=reset)
        w.fields['reset_q'].when=lambda:w.operation.key!='full' or v('batch_jpeg_matrices')
        custom_q=QCheckBox('Использовать изменённые матрицы');f('batch_jpeg_matrices','Свои базовые матрицы Q для полной серии',widget=custom_q)
        w.fields['qy_edit'].when=lambda:w.operation.key!='full' or v('batch_jpeg_matrices')
        w.fields['qc_edit'].when=lambda:w.operation.key!='full' or v('batch_jpeg_matrices')
        def full():
            source={'source':v('source'),'factor':int(v('factor'))} if v('input_mode')=='Из крупного исходника' else subset('nearest','bicubic')
            return {**source,'chroma':v('chroma'),**({'qy':c.qy.copy(),'qc':c.qc.copy()} if v('batch_jpeg_matrices') else {})}
        add('full','Полная работа и отчёт','Все серии А–Г по методичке. Из большого исходника программа сама подготовит два BMP. Параметры одиночного JPEG здесь не используются.',
            ('input_mode','source','nearest','bicubic'),('factor','chroma','batch_jpeg_matrices','qy_edit','qc_edit','reset_q'),lab61.run_all,full,'BMP/JPEG, сравнения, таблицы, графики и отчёт MD/HTML.')
        # Preparation always uses its own visible source, regardless of the full-run mode.
        f('prepare_source','Изображение для подготовки',True,widget=type(c.source)(''))
        f('prepare_factor','Уменьшение каждой стороны',widget=QComboBox());w.fields['prepare_factor'].widget.addItems(['4','8','2','16'])
        w.fields['prepare_factor'].when=lambda:w.operation.key=='prepare' or not(v('resize_width') and v('resize_height'))
        add('prepare','Подготовить Nearest и Bicubic','Создаёт два BMP для следующих работ. После расчёта они появятся во вкладке «Файлы результата».',
            ('prepare_source',),('prepare_factor',),lab61.prepare,lambda:{'source':v('prepare_source'),'factor':int(v('prepare_factor'))},'Два BMP и сравнение интерполяций.')
        add('single','Один опыт ДКП и квантования','Обработать только файл ниже с указанными матрицами и множителями. Для применения новых настроек запустите опыт заново.',
            ('manual_image',),('mode','chroma','scale_y','scale_c','qy_edit','qc_edit','reset_q'),lab61.single,
            lambda:{'image':v('manual_image'),'mode':v('mode'),'chroma':v('chroma'),'scale_y':v('scale_y'),'scale_c':v('scale_c'),'qy':c.qy.copy(),'qc':c.qc.copy()},'Восстановленное изображение, разность, коэффициенты и PSNR.')
        add('resize','Изменить размер изображения','Применяется только к выбранному файлу. Если обе точные стороны равны нулю, используется масштаб уменьшения.',
            ('manual_image',),('resize_method','resize_width','resize_height','prepare_factor'),manual_ops.resize_image,
            lambda:{'input':v('manual_image'),'interpolation':v('resize_method'),'width':v('resize_width'),'height':v('resize_height'),'factor':int(v('prepare_factor'))},'Отдельный BMP нового размера.')
        add('jpeg','Сохранить настоящий JPEG','Экспорт Pillow с указанным качеством и прореживанием. Матрицы учебной модели в этой операции не используются.',
            ('manual_image',),('jpeg_quality','mode'),manual_ops.convert_jpeg,lambda:{'input':v('manual_image'),'quality':v('jpeg_quality'),'mode':v('mode')},'JPEG, декодированный BMP и метрики.')
        add('compare','Сравнить два изображения','Первый файл — эталон, второй — сравниваемый результат; размеры должны совпадать.',
            ('manual_image','compare_second'),(),manual_ops.compare_images,lambda:{'lab':61,'reference':v('manual_image'),'candidate':v('compare_second')},'PSNR/MSE и изображение разности.')
    elif c.lab==64:
        for key,label,required in [('image','Основное изображение (Bicubic из ЛР61)',True),('image2','Второе изображение',True),('image_352','BMP для хронометража (необязательно)',False),('compare_image','Сравниваемое изображение',True)]:f(key,label,required)
        for key,label in [('scales','Пять множителей Q через «;»'),('repeats','Повторений измерения времени'),('a','Предпоследняя цифра билета a'),('b','Последняя цифра билета b'),('transform','Преобразование'),('block','Сторона блока'),('lossless','Режим без квантования'),('no_dc','Удалить DC F(0,0)'),('use_mask','Применить маску коэффициентов'),('block_x','X левого верхнего пикселя'),('block_y','Y левого верхнего пикселя')]:f(key,label)
        f('scale','Множитель квантования',when=lambda:not v('lossless'))
        matrix('quant_edit','Изменить матрицу квантования','quant');w.fields['quant_edit'].when=lambda:not v('lossless')
        matrix('mask_edit','Изменить маску 0/1','mask',True);w.fields['mask_edit'].when=lambda:v('use_mask')
        f('batch_custom_quant','Своя базовая Q для полной серии (адаптируется под размер блока)')
        matrix('batch_quant_edit','Изменить базовую матрицу квантования Q','quant');w.fields['batch_quant_edit'].when=lambda:v('batch_custom_quant')
        add('full','Полная работа и отчёт','Все преобразования и серии по методичке. Если BMP хронометража не указан, он создаётся из основного изображения. a/b нужны для включения домашнего задания.',
            ('image','image2','image_352'),('scales','repeats','a','b','batch_custom_quant','batch_quant_edit'),lab64.run_all,full64,'Таблицы частот, Q, DC, времени, изображения и полный отчёт.')
        def single():
            cfg={'image':v('image'),'transform':v('transform'),'block':int(v('block')),'lossless':v('lossless'),'remove_dc':v('no_dc')}
            if not v('lossless'):cfg.update(scale=v('scale'),quant=c.quant.copy())
            if v('use_mask'):cfg['mask']=c.mask.copy()
            return cfg
        add('single','Один опыт спектрального преобразования','Выполняет прямое и обратное преобразование всего основного изображения. Размеры блоков автоматически ограничены выбранным преобразованием.',
            ('image',),('transform','block','lossless','scale','quant_edit','no_dc','use_mask','mask_edit'),lab64.single,single,'Восстановление, PSNR, разность и спектральные коэффициенты.')
        add('spectrum','Спектр выбранного блока','Вырезает N×N из основного изображения в координатах X,Y и рассчитывает его спектр.',
            ('image',),('transform','block','block_x','block_y'),manual_ops.calculate_spectrum,
            lambda:{'input':v('image'),'transform':v('transform'),'block':int(v('block')),'x':v('block_x'),'y':v('block_y')},'Исходный блок, коэффициенты и иллюстрации.')
        side=QSpinBox();side.setRange(1,4096);side.setValue(8);f('crop_side','Сторона вырезаемого квадрата, px',widget=side)
        add('crop','Вырезать блок изображения','Сохраняет участок N×N без преобразования.',('image',),('crop_side','block_x','block_y'),manual_ops.crop_image,
            lambda:{'input':v('image'),'lab':64,'width':v('crop_side'),'height':v('crop_side'),'x':v('block_x'),'y':v('block_y')},'Отдельный PNG выбранного блока.')
        def home():
            if v('a')<0 or v('b')<0:raise ValueError('Для домашнего задания укажите обе цифры билета a и b')
            return subset('a','b')
        add('home','Домашнее задание Адамара','Только численный расчёт 4×4 по вашим цифрам билета; изображение не требуется.',(),('a','b'),actions.homework64,home,'Исходная матрица, два спектра и обратная проверка.')
        add('prepare352','Подготовить BMP 352×288','Создаёт RGB24 BMP из основного изображения для измерений времени.',('image',),(),actions.prepare352,lambda:{'input':v('image')},'BMP для хронометража.')
        add('camera','Получить кадр камеры','Камера устройства должна быть доступна; требуется opencv-python. Полученный кадр сохраняется как RGB24 352×288.',(),(),actions.camera,lambda:{},'BMP кадра камеры.')
        add('compare','Сравнить два изображения','Сравнивает основное изображение и явно выбранный результат.',('image','compare_image'),(),manual_ops.compare_images,lambda:{'lab':64,'reference':v('image'),'candidate':v('compare_image')},'PSNR, MSE и разность.')
    elif c.lab==65:
        f('image','Чистое исходное изображение',True);f('noisy_input','Файл, к которому применить фильтр',True)
        f('manual_image','Сравниваемый результат',True)
        f('reference_optional','Чистый эталон (необязательно)',widget=type(c.image)(''))
        for key,label in [('seed','Seed (воспроизводимость шума)'),('variant','Домашний вариант'),('home_sigma','σ домашнего гауссова ядра'),('noise','Модель шума'),('filter','Фильтр'),('auto_noise_sigma','Оценивать σ по выбранному эталону')]:f(key,label)
        f('interpret','Значение параметра гауссова шума',when=lambda:v('noise')=='gaussian')
        f('noise_val','Интенсивность / вероятность шума',when=lambda:v('noise')!='none')
        f('size','Сторона окна',when=lambda:v('filter') in ('Гауссов','Усредняющий','Медианный','Адаптивный','Своя маска'))
        f('sigma','σ гауссова ядра',when=lambda:v('filter')=='Гауссов')
        f('threshold','Порог, %',when=lambda:v('filter')=='Пороговый')
        w.fields['seed'].when=lambda:w.operation.key=='full' or v('noise')!='none'
        f('sigma_noise','σ шума в уровнях пикселей',when=lambda:v('filter')=='Адаптивный' and (not v('auto_noise_sigma') or not v('reference_optional')))
        w.fields['auto_noise_sigma'].when=lambda:v('filter')=='Адаптивный' and bool(v('reference_optional'))
        matrix('kernel_edit','Изменить свою маску','kernel');w.fields['kernel_edit'].when=lambda:v('filter')=='Своя маска'
        matrix('home_edit','Изменить матрицу домашнего задания','home_matrix')
        def home():return {'home_variant':int(v('variant')),'home_sigma':v('home_sigma'),'home_matrix':c.home_matrix.copy()}
        def noise():return {'noise_type':v('noise'),'seed':v('seed'),**({'noise_value':v('noise_val')} if v('noise')!='none' else {}),**({'noise_interpretation':v('interpret')} if v('noise')=='gaussian' else {})}
        def filt():
            cfg={'filter':v('filter')}
            if w.active('size'):cfg['size']=int(v('size'))
            if w.active('sigma'):cfg['sigma']=v('sigma')
            if w.active('threshold'):cfg['threshold']=v('threshold')
            if w.active('kernel_edit'):cfg['kernel']=c.kernel.copy()
            return cfg
        add('full','Полная работа и отчёт','Серии шума и все фильтры по методичке, включая контроль без шума. Выбор отдельного фильтра не меняет эту полную программу.',('image',),('seed','interpret','variant','home_sigma','home_edit'),lab65.run_all,
            lambda:{'image':v('image'),'seed':v('seed'),'noise_interpretation':v('interpret'),**home()},'Все изображения, графики PSNR, домашнее задание и отчёт.')
        # Full-report interpretation is always relevant, independent of hidden single-noise selector.
        f('batch_interpret','Шкала гауссова шума для полной серии',widget=QComboBox());w.fields['batch_interpret'].widget.addItems(['variance_fraction','std_fraction'])
        w.operations[-1].parameters=('seed','batch_interpret','variant','home_sigma','home_edit')
        w.operations[-1].build=lambda:{'image':v('image'),'seed':v('seed'),'noise_interpretation':v('batch_interpret'),**home()}
        add('single','Добавить шум и применить один фильтр','Применяется к чистому исходнику: сначала создаётся указанный шум, затем выбранный фильтр. Ненужные параметры скрыты.',('image',),('noise','noise_val','interpret','seed','filter','size','sigma','threshold','kernel_edit'),lab65.single,lambda:{'image':v('image'),**noise(),**filt()},'Зашумлённое и фильтрованное изображения, разность и PSNR.')
        add('noise','Только добавить шум','Создаёт отдельный зашумлённый BMP без фильтрации. Чтобы обработать его дальше, выберите операцию фильтра и используйте файл из результатов.',('image',),('noise','noise_val','interpret','seed'),manual_ops.noise_only,lambda:{'input':v('image'),**noise()},'Зашумлённый BMP и метрики относительно исходника.')
        add('filter','Применить фильтр к готовому файлу','Новый шум не добавляется. Обрабатывается только файл «к которому применить фильтр». Эталон нужен лишь для PSNR и автоматической оценки σ.',('noisy_input','reference_optional'),('filter','size','sigma','threshold','kernel_edit','auto_noise_sigma','sigma_noise'),manual_ops.filter_only,
            lambda:{'input':v('noisy_input'),'reference':v('reference_optional'),'sigma_noise_auto':v('auto_noise_sigma') if w.active('auto_noise_sigma') else False,**({'sigma_noise':v('sigma_noise')} if w.active('sigma_noise') else {}),**filt()},'Отфильтрованный BMP и сравнение; PSNR при наличии эталона.')
        add('home','Домашнее задание фильтрации','Только расчёт медиан и ядра для выбранного варианта; изображение не требуется.',(),('variant','home_sigma','home_edit'),actions.homework65,home,'Подробное решение, медианы и нормированное ядро.')
        add('compare','Сравнить два изображения','Сопоставляет чистый эталон с указанным результатом.',('image','manual_image'),(),manual_ops.compare_images,lambda:{'lab':65,'reference':v('image'),'candidate':v('manual_image')},'PSNR/MSE и разность.')
    elif c.lab=='FFmpeg':
        f('video','Исходное видео',True);f('ref_video','Эталон для сравнения',True);f('result_video','Закодированное видео',True)
        for key,label in [('ffmpeg','FFmpeg (имя в PATH или путь)'),('ffprobe','FFprobe (имя в PATH или путь)'),('resolutions','Разрешения серии, ШxВ через «;»'),('rate_resolutions','Разрешения серии битрейтов'),('multipliers','Множители от измеренного R0'),('codec','Кодек'),('one_resolution','Разрешение результата'),('bitrate','Целевой битрейт, бит/с'),('frame_seconds','Положение кадра, с')]:f(key,label)
        tools=lambda:{'ffmpeg':v('ffmpeg') or 'ffmpeg','ffprobe':v('ffprobe') or 'ffprobe'}
        def full():
            sizes=c._res_list(v('resolutions'));rates=c._res_list(v('rate_resolutions'));mult=numbers(v('multipliers'))
            if len(sizes)<5 or not {(4096,2160),(1920,1080),(1280,720)}.issubset(sizes):raise ValueError('Полный отчёт: нужны ≥5 разрешений, включая 4096×2160, 1920×1080 и 1280×720')
            if len(rates)<3 or not set(rates).issubset(sizes):raise ValueError('Для битрейтов нужны ≥3 разрешений из основной серии')
            if not {3.,1.,.5,.25,.05}.issubset(mult):raise ValueError('Нужны множители 3;1;0.5;0.25;0.05')
            return {'source':v('video'),'codecs':list(lab_ffmpeg.CODECS),'resolutions':sizes,'bitrate_resolutions':rates,'multipliers':mult,'bitrate_bps':v('bitrate'),**tools()}
        add('full','Полная работа и отчёт — длительный расчёт','Один 4K-источник, все четыре кодека, 20 сравнений разрешений и 60 точек битрейта. AV1/4K требует много времени и места; для знакомства выберите один вариант.',('video',),('resolutions','rate_resolutions','multipliers','bitrate','ffmpeg','ffprobe'),lab_ffmpeg.run_all,full,'Видео, эталоны, PSNR/SSIM, скорость, графики и отчёт.')
        add('check','Проверить FFmpeg и кодировщики','Проверка установленной сборки; видео не требуется.',(),('ffmpeg','ffprobe'),actions.check_video_tools,tools,'Таблица доступности четырёх кодировщиков.')
        add('single','Один вариант кодирования и сравнение','Подготавливает эталон выбранного размера и кодирует его выбранным кодеком. Выбор кодека применяется именно к этому запуску.',('video',),('codec','one_resolution','bitrate','ffmpeg','ffprobe'),lab_ffmpeg.single,
            lambda:{'source':v('video'),'codec':v('codec'),'codecs':[v('codec')],'resolutions':[c._res_list(v('one_resolution'))[0]],'single_resolution':c._res_list(v('one_resolution'))[0],'bitrate_bps':v('bitrate'),**tools()},'Видео, кадры сравнения, PSNR и SSIM.')
        add('prepare','Подготовить один эталон FFV1','Масштабирует указанное видео bicubic и сохраняет эталон без потерь.',('video',),('one_resolution','ffmpeg','ffprobe'),manual_ops.video_prepare,lambda:{'source':v('video'),'size':c._res_list(v('one_resolution'))[0],**tools()},'MKV FFV1 нужного разрешения и первый кадр.')
        add('encode','Только закодировать выбранное видео','Размер кадра не меняется; сравнение с эталоном не выполняется.',('video',),('codec','bitrate','ffmpeg','ffprobe'),manual_ops.video_encode,lambda:{'source':v('video'),'codec':v('codec'),'bitrate':v('bitrate'),**tools()},'Кодированное MKV, фактический битрейт и время.')
        add('metrics','Сравнить два готовых видео','Эталон и результат должны совпадать по размерам, fps и временному интервалу.',('ref_video','result_video'),('ffmpeg','ffprobe'),manual_ops.video_metrics,lambda:{'reference':v('ref_video'),'candidate':v('result_video'),**tools()},'PSNR, SSIM и кадры сравнения.')
        add('frame','Извлечь кадр из видео','Применяется к исходному видео, выбранному ниже. Никакой скрытый последний результат не подставляется.',('video',),('frame_seconds','ffmpeg','ffprobe'),manual_ops.video_frame,lambda:{'source':v('video'),'seconds':v('frame_seconds'),**tools()},'PNG выбранного кадра.')
    elif c.lab=='Audacity':
        f('music','Музыка WAV/FLAC без предыдущих потерь')
        for key,label in [('use_noise','Включить белый шум'),('duration','Длина исследуемого фрагмента, с'),('tone','Частота контрольного тона, Гц'),('codec','Кодек'),('bitrates','Битрейты, кбит/с через «;»'),('codec_rate','Частота кодирования, Гц (0 — исходная)'),('ffmpeg_path','FFmpeg (имя в PATH или путь)'),('target_rate','Частота результата / сравнения, Гц'),('single_bitrate','Битрейт, кбит/с'),('has_marker','Выравнивать файлы по контрольному тону'),('manual_channels','Число каналов при сравнении')]:f(key,label)
        f('seed','Seed белого шума',when=lambda:v('use_noise'))
        f('manual_audio','Обрабатываемый аудиофайл',True);f('audio_cmp_ref','Эталонный аудиофайл',True);f('audio_cmp_test','Сравниваемый аудиофайл',True)
        def common():
            if not v('music') and not v('use_noise'):raise ValueError('Выберите музыку или включите белый шум')
            return {'music':v('music'),'use_noise':v('use_noise'),'duration':v('duration'),'seed':v('seed'),'tone':int(v('tone'))}
        def codec():return {'codec':v('codec'),'bitrates':numbers(v('bitrates'),int),'codec_rate':int(v('codec_rate')),'ffmpeg':v('ffmpeg_path') or 'ffmpeg'}
        def full():
            if not v('music'):raise ValueError('Для полной работы выберите музыкальный WAV/FLAC; для опыта только с шумом выберите отдельную операцию')
            if not v('use_noise'):raise ValueError('Полная работа включает музыку и белый шум — включите белый шум')
            return {**common(),**codec()}
        add('full','Полная работа и отчёт','Музыка и белый шум: каскад передискретизации и выбранный кодек. Прослушивание и два набора оценок выполняются после расчёта.',('music',),('use_noise','duration','tone','seed','codec','bitrates','codec_rate','ffmpeg_path'),lab_audacity.run_all,full,'WAV этапов и разностей, кодированные файлы, спектры и отчёт.')
        add('resample','Опыт: каскадная передискретизация','96→44,1→48→32→44,1 кГц. Без выбранной музыки обрабатывается только включённый белый шум.',('music',),('use_noise','duration','tone','seed'),lab_audacity.single,lambda:{**common(),'mode':'resample'},'WAV всех этапов, разность и спектры.')
        add('codec','Опыт: серия битрейтов','Один кодек и указанные битрейты; без передискретизации каскадом.',('music',),('use_noise','duration','tone','seed','codec','bitrates','codec_rate','ffmpeg_path'),lab_audacity.single,lambda:{**common(),**codec(),'mode':'codec'},'Сжатые и декодированные файлы, разности и графики.')
        add('file_resample','Передискретизировать один файл','Только указанный файл, без добавления шума и контрольного тона.',('manual_audio',),('target_rate',),manual_ops.audio_resample,lambda:{'input':v('manual_audio'),'rate':v('target_rate')},'WAV новой частоты и фактические параметры.')
        add('file_encode','Закодировать один файл','Только указанный аудиофайл с выбранным кодеком, частотой и битрейтом.',('manual_audio',),('codec','target_rate','single_bitrate','ffmpeg_path'),manual_ops.audio_encode,lambda:{'input':v('manual_audio'),'codec':v('codec'),'rate':v('target_rate'),'bitrate_kbps':v('single_bitrate'),'ffmpeg':v('ffmpeg_path') or 'ffmpeg'},'Кодированный аудиофайл и параметры потока.')
        add('compare','Сравнить два аудиофайла','Декодирует оба файла с общей частотой и каналами. Отметьте выравнивание только при наличии контрольного тона в обоих файлах.',('audio_cmp_ref','audio_cmp_test'),('target_rate','manual_channels','has_marker','ffmpeg_path'),manual_ops.audio_compare,lambda:{'reference':v('audio_cmp_ref'),'candidate':v('audio_cmp_test'),'rate':v('target_rate'),'channels':int(v('manual_channels')),'has_marker':v('has_marker'),'ffmpeg':v('ffmpeg_path') or 'ffmpeg'},'Разностный WAV, спектры и RMS/SNR.')
    else:
        f('reference','Эталонное изображение',True);f('tested','Готовая изменённая версия (необязательно)')
        f('distortion','Как создать тест',when=lambda:not v('tested'))
        f('radius','Радиус размытия',when=lambda:not v('tested') and v('distortion')=='Gaussian blur')
        f('quality','Качество JPEG, 1–100',when=lambda:not v('tested') and v('distortion')=='JPEG')
        f('observer','Код одногруппника (кроме автора)',True)
        conditions=('origin','display','distance','lighting','deviations')
        for key,label in zip(conditions,('Сцена и источник эталона','Монитор, разрешение и масштаб',
                                        'Расстояние до экрана (с единицами)','Освещение',
                                        'Обработка готового файла, отклонения и замечания')):
            f(key,label,widget=QLineEdit(w))
        def common():
            cfg={'reference':v('reference'),**{k:v(k) for k in conditions}}
            if v('tested'):cfg['tested']=v('tested')
            else:
                cfg['distortion']=v('distortion')
                cfg['radius' if v('distortion')=='Gaussian blur' else 'quality']=v('radius') if v('distortion')=='Gaussian blur' else v('quality')
            return cfg
        inputs=('reference','tested');params=('distortion','radius','quality')
        add('full','Подготовить презентацию и отчёт DSIS','Создаёт тестовую пару и презентацию, использует уже собранные голоса этой пары. Если голосов нет, отчёт остаётся подготовкой эксперимента. Затем выберите показ наблюдателю.',inputs,params+conditions,lab_itu500.run_all,common,'Эталон, тест, разность, PPTX, статистика и отчёт.')
        add('prepare','Только подготовить пару изображений','Создаёт изменённый файл или загружает явно выбранную тестовую версию.',inputs,params,lab_itu500.single,common,'Эталон, тест и разность для проверки перед показом.')
        add('present','Провести показ одному наблюдателю','Введите уникальный код. Откроется полноэкранный DSIS: 10/3/10/11 секунд. Балл выставляет участник. Повторите минимум с тремя одногруппниками.',inputs+('observer',),params+conditions,'dsis',lambda:{**common(),'observer':v('observer')},'Реальный голос в общем журнале этой пары и обновлённый полный отчёт.')
        score=QComboBox();score.addItem('Выберите балл…')
        for grade,label in lab_itu500.SCALE.items():score.addItem(f'{grade} — {label}',grade)
        f('score','Фактическая оценка наблюдателя',widget=score)
        confirmed=QCheckBox('Просмотр уже проведён');f('confirmed','Подтверждаю, что просмотр проведён',widget=confirmed)
        def vote():
            if v('score') not in lab_itu500.SCALE:raise ValueError('Выберите фактическую оценку')
            if not v('confirmed'):raise ValueError('Подтвердите, что наблюдатель уже посмотрел эту пару')
            return {**common(),'observer':v('observer'),'score':int(v('score')),'confirmed':True}
        add('manual_vote','Внести оценку после внешнего показа','Только реальная оценка после проведённого просмотра. Запись будет отмечена как ручная; время предъявления программа не контролирует.',
            inputs+('observer',),('score','confirmed')+params+conditions,actions.manual_vote,vote,'Голос в журнале этой пары и обновлённый полный отчёт.')
        add('stats','Пересчитать статистику собранных голосов','Новые голоса не добавляются; расчёт относится только к выбранной паре изображений.',inputs,params,lab_itu500.statistics_only,common,'CSV/JSON среднего, разброса и доверительных интервалов.')

    # Human-readable labels retain stable enum values in item data.
    translations={'average':'Усреднение соседних отсчётов','nearest':'Ближайший сосед',
        'bicubic':'Бикубическая интерполяция','bilinear':'Билинейная интерполяция','lanczos':'Ланцош',
        'gaussian':'Гауссов шум','impulse':'Импульсный шум (соль и перец)','none':'Без добавления шума',
        'variance_fraction':'Дисперсия: σ пикселя = 255·√v','std_fraction':'СКО: σ пикселя = 255·v',
        'Gaussian blur':'Гауссово размытие'}
    for key in ('chroma','resize_method','noise','interpret','batch_interpret','distortion'):
        if key in w.fields:
            widget=w.fields[key].widget
            for index in range(widget.count()):
                original=widget.itemText(index)
                if original in translations:
                    widget.setItemData(index,original);widget.setItemText(index,translations[original])
