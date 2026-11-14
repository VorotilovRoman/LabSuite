"""Единые математические функции лабораторных работ 61, 64 и 65.

Все значения изображений — float64 в шкале 0..255, RGB по последней оси.
Отношение сжатия по энтропии является оценкой, НЕ размером JPEG-файла.
"""
from __future__ import annotations

from functools import lru_cache
from time import perf_counter
import numpy as np
from scipy.fft import dctn, idctn, fft2, ifft2
from scipy.ndimage import convolve, median_filter, uniform_filter

QY_STANDARD = np.array([
 [16,11,10,16,24,40,51,61], [12,12,14,19,26,58,60,55],
 [14,13,16,24,40,57,69,56], [14,17,22,29,51,87,80,62],
 [18,22,37,56,68,109,103,77], [24,35,55,64,81,104,113,92],
 [49,64,78,87,103,121,120,101], [72,92,95,98,112,100,103,99]], dtype=float)
QC_STANDARD = np.array([
 [17,18,24,47,99,99,99,99], [18,21,26,66,99,99,99,99],
 [24,26,56,99,99,99,99,99], [47,66,99,99,99,99,99,99],
 [99,99,99,99,99,99,99,99], [99,99,99,99,99,99,99,99],
 [99,99,99,99,99,99,99,99], [99,99,99,99,99,99,99,99]], dtype=float)


def as_u8(a):
    return np.clip(np.rint(a), 0, 255).astype(np.uint8)


def mse(a, b):
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if a.shape != b.shape:
        raise ValueError('Размеры двух изображений не совпадают')
    return float(np.mean((a-b)**2))


def psnr(a, b):
    error = mse(a, b)
    return float('inf') if error == 0 else float(10*np.log10(255.0**2/error))


def rgb_to_yuv(image, mode='4:4:4', method='average'):
    """BT.601-подобная YUV, U=.564(B-Y), V=.713(R-Y).
    Усреднение цветности перед прореживанием снижает алиасинг; nearest — отдельная опция.
    """
    p = np.asarray(image, dtype=float)
    if p.ndim != 3 or p.shape[2] != 3:
        raise ValueError('Нужно изображение RGB H×W×3')
    r,g,b = p[...,0],p[...,1],p[...,2]
    y = 0.299*r + 0.587*g + 0.114*b
    u, v = .564*(b-y), .713*(r-y)
    if mode not in ('4:4:4','4:2:2','4:2:0'):
        raise ValueError(f'Неизвестная субдискретизация: {mode}')
    if method not in ('average','nearest'):
        raise ValueError(f'Неизвестный метод прореживания цветности: {method}')
    if mode == '4:4:4': return y-128, u, v
    sy, sx = (1,2) if mode == '4:2:2' else (2,2)
    def reduce(z):
        if method == 'nearest': return z[::sy, ::sx].copy()
        h,w = z.shape
        padded=np.pad(z,((0,(-h)%sy),(0,(-w)%sx)),mode='edge')
        return padded.reshape(padded.shape[0]//sy,sy,padded.shape[1]//sx,sx).mean(axis=(1,3))
    return y-128,reduce(u),reduce(v)


def yuv_to_rgb(y_shift,u,v,mode='4:4:4'):
    h,w=y_shift.shape
    sy,sx={'4:4:4':(1,1),'4:2:2':(1,2),'4:2:0':(2,2)}[mode]
    u=np.repeat(np.repeat(u,sy,axis=0),sx,axis=1)[:h,:w]
    v=np.repeat(np.repeat(v,sy,axis=0),sx,axis=1)[:h,:w]
    y=y_shift+128.0
    return as_u8(np.stack([y+1.402*v, y-.344136*u-.714136*v, y+1.772*u],axis=-1))


def luminance(image):
    p=np.asarray(image,dtype=float)
    return p if p.ndim==2 else .299*p[...,0]+.587*p[...,1]+.114*p[...,2]


@lru_cache(maxsize=10)
def transform_matrix(name, n):
    if name=='Адамар':
        if n & (n-1): raise ValueError('Адамар требует размер степени 2')
        h=np.array([[1.0]])
        while h.shape[0]<n: h=np.block([[h,h],[h,-h]])
        # Упорядочение по sequency: число перемен знака возрастает от DC к высоким частотам.
        order=np.argsort(np.count_nonzero(np.diff(h,axis=1)!=0,axis=1),kind='stable')
        return h[order]/np.sqrt(n)
    if name=='Целочисленное':
        if n!=4: raise ValueError('Целочисленное (H.264-подобное) только для 4×4')
        c=np.array([[1,1,1,1],[2,1,-1,-2],[1,-1,-1,1],[1,-2,2,-1]],float)
        return c/np.linalg.norm(c,axis=1,keepdims=True)
    raise ValueError(name)


def transform_forward(blocks, name):
    """Блочное N×N преобразование; массив [...,N,N] целиком без Python-циклов."""
    if name=='ДКП':return dctn(blocks,type=2,norm='ortho',axes=(-2,-1))
    if name=='Фурье':
        n=blocks.shape[-1]
        order=np.argsort(np.abs(np.fft.fftfreq(n)),kind='stable')
        return np.take(np.take(fft2(blocks,axes=(-2,-1),norm='ortho'),order,axis=-2),order,axis=-1)
    c=transform_matrix(name,blocks.shape[-1])
    return np.matmul(np.matmul(c,blocks),c.T)


def transform_inverse(blocks,name):
    if name=='ДКП':return idctn(blocks,type=2,norm='ortho',axes=(-2,-1))
    if name=='Фурье':
        n=blocks.shape[-1]
        order=np.argsort(np.abs(np.fft.fftfreq(n)),kind='stable')
        inverse_order=np.argsort(order)
        x=np.take(np.take(blocks,inverse_order,axis=-2),inverse_order,axis=-1)
        return ifft2(x,axes=(-2,-1),norm='ortho').real
    c=transform_matrix(name,blocks.shape[-1])
    return np.matmul(np.matmul(c.T,blocks),c)


def to_blocks(image, n):
    a=np.asarray(image,dtype=float)
    if a.ndim!=2:raise ValueError('Ожидается плоский канал изображения')
    h,w=a.shape
    v=np.pad(a,((0,(-h)%n),(0,(-w)%n)),mode='edge')
    bh,bw=v.shape[0]//n,v.shape[1]//n
    blocks=v.reshape(bh,n,bw,n).transpose(0,2,1,3).copy()
    return blocks,(h,w)


def from_blocks(blocks,shape):
    bh,bw,n,_=blocks.shape
    return blocks.transpose(0,2,1,3).reshape(bh*n,bw*n)[:shape[0],:shape[1]]


def resized_quant(base,n):
    """Интерполяция учебной матрицы; значения строго положительны."""
    from scipy.ndimage import zoom
    base=np.asarray(base,dtype=float)
    if base.shape==(n,n):return base.copy()
    # Изменение размера учебной JPEG-матрицы, не утверждаем что стандарт для N != 8.
    from PIL import Image
    a=np.array(Image.fromarray(base.astype('float32'),mode='F').resize((n,n),Image.Resampling.BILINEAR))
    return np.maximum(a,1e-6)


def spectral_process(channel, transform='ДКП', n=8, quant=None, scale=1., mask=None,
                     remove_dc=False, bypass_quant=False):
    """Вернуть восстановление, квантованные коэффициенты, длительность ПРЯМОГО преобразования.
    mask: 1 — коэффициент сохраняется, 0 — удаляется. Для FFT квантуются Re и Im отдельно.
    """
    if scale<=0 or not np.isfinite(scale): raise ValueError('Масштаб квантования должен быть > 0')
    blocks,shape=to_blocks(channel,n)
    t0=perf_counter()
    spec=transform_forward(blocks,transform)
    elapsed=perf_counter()-t0
    if quant is None:q=np.ones((n,n))
    else:
        q=resized_quant(quant,n)*scale
        if np.any(~np.isfinite(q)) or np.any(q<=0):raise ValueError('Матрица квантования должна быть положительной')
    if bypass_quant:q=np.ones((n,n))
    if bypass_quant:coeff=spec.copy()
    elif np.iscomplexobj(spec):
        coeff=np.rint(spec.real/q)+1j*np.rint(spec.imag/q)
    else:coeff=np.rint(spec/q)
    if mask is not None:
        mask=np.asarray(mask)
        if mask.shape!=(n,n):raise ValueError(f'Маска должна иметь размер {n}×{n}')
        coeff=coeff*(mask!=0)
    if remove_dc:coeff=coeff.copy();coeff[...,0,0]=0
    out=transform_inverse(coeff*q,transform)
    return from_blocks(out,shape),coeff,elapsed


def coefficient_visualization(coeff,limit_h=None,limit_w=None):
    a=np.log1p(np.abs(coeff).astype(float))
    vmax=np.maximum(a.max(axis=(-2,-1),keepdims=True),1e-12)
    vis=(a/vmax*255).astype(np.uint8)
    h=coeff.shape[0]*coeff.shape[2]
    w=coeff.shape[1]*coeff.shape[3]
    output=from_blocks(vis,(h,w))
    return output[:limit_h if limit_h is not None else h,:limit_w if limit_w is not None else w]


def estimate_entropy_ratio(coeff_groups, raw_bytes):
    """Грубая нижняя граница числа битов по нулевому порядку, не размер файла JPEG."""
    arrays=[]
    for x in coeff_groups:
        a=np.asarray(x)
        if np.iscomplexobj(a):arrays.extend((a.real.ravel(),a.imag.ravel()))
        else:arrays.append(a.ravel())
    a=np.concatenate(arrays)
    if len(a)==0:return float('nan')
    _,counts=np.unique(a,return_counts=True)
    p=counts/counts.sum()
    entropy=-np.sum(p*np.log2(p))
    # + 1 bit on every 64 values for side-info to avoid 0-bit nonsense
    estimate_bits=max(len(a)*float(entropy)+len(a)/64,1.)
    return float(raw_bytes*8/estimate_bits)


def gaussian_kernel(size,sigma):
    if size<1 or size%2!=1 or sigma<=0:raise ValueError('Нечетный размер и σ > 0 обязательны')
    ax=np.arange(size)-size//2
    xx,yy=np.meshgrid(ax,ax)
    h=np.exp(-(xx*xx+yy*yy)/(2*sigma*sigma));return h/h.sum()


def filter_channels(img,kernel):
    a=np.asarray(img,float)
    if a.ndim==2:return convolve(a,kernel,mode='reflect')
    return np.stack([convolve(a[...,c],kernel,mode='reflect') for c in range(a.shape[2])],axis=-1)


def gaussian_blur(img,size,sigma):return np.clip(filter_channels(img,gaussian_kernel(size,sigma)),0,255)

def mean_blur(img,size):return np.clip(filter_channels(img,np.full((size,size),1./size**2)),0,255)

def median_blur(img,size):
    a=np.asarray(img,float)
    if size<1 or size%2!=1:raise ValueError('Размер медианного окна должен быть положительным нечетным')
    if a.ndim==2:return median_filter(a,size=size,mode='reflect')
    return np.stack([median_filter(a[...,c],size=size,mode='reflect') for c in range(a.shape[2])],axis=-1)


def threshold_filter(img,percent,low_sigma=1.0,avg_size=3):
    """Порог высокочастотного остатка: L + Tθ(x−L).

    avg_size сохранён для совместимости прежних вызовов и не участвует в
    расчёте: усреднение сохранённого остатка меняет заданный алгоритм.
    """
    lo=gaussian_blur(img,5,low_sigma)
    hi=np.asarray(img,float)-lo
    th=255.*percent/100.
    # Сохранённые высокочастотные составляющие нельзя повторно усреднять:
    # описанная в методичке модель — low-pass + порогованный residual.
    return np.clip(lo+np.where(np.abs(hi)>th,hi,0),0,255)


def adaptive_filter(img,sigma_noise,win=3):
    if not np.isfinite(sigma_noise) or sigma_noise<0 or win<1 or win%2==0:
        raise ValueError('Оценка σ шума должна быть неотрицательной, а окно — положительным нечетным')
    a=np.asarray(img,float)
    if a.ndim==2:a=a[:,:,None];squeeze=True
    else:squeeze=False
    out=np.empty_like(a)
    for c in range(a.shape[2]):
        z=a[...,c]
        loc=uniform_filter(z,size=win,mode='reflect')
        var=np.maximum(uniform_filter(z*z,size=win,mode='reflect')-loc*loc,0)
        factor=np.clip(sigma_noise*sigma_noise/np.maximum(var,1e-12),0,1)
        out[...,c]=z-factor*(z-loc)
    out=np.clip(out,0,255)
    return out[...,0] if squeeze else out


def add_noise(original,kind,value,seed=42,interpretation='variance_fraction'):
    """kind gaussian/impulse; value for gaussian is fractional variance OR std fraction.
    Impulse value — fraction of pixels (not channels) replaced by salt/pepper.
    """
    a=np.asarray(original,float)
    rng=np.random.default_rng(seed)
    if not np.isfinite(value) or value<0:
        raise ValueError('Уровень шума должен быть конечным неотрицательным числом')
    if kind=='gaussian':
        sigma=255*(np.sqrt(value) if interpretation=='variance_fraction' else value)
        return np.clip(a+rng.normal(0,sigma,size=a.shape),0,255)
    if kind=='impulse':
        if not 0<=value<=1:raise ValueError('Вероятность должна быть 0..1')
        mask=rng.random(a.shape[:2])<value
        salt=rng.random(a.shape[:2])<.5
        r=a.copy()
        r[mask]=np.where(salt[mask,None],255.,0.) if a.ndim==3 else np.where(salt[mask],255.,0.)
        return r
    if kind=='none':return a.copy()
    raise ValueError(kind)


def median_central(matrix):
    a=np.asarray(matrix,dtype=float)
    if a.shape!=(4,4):raise ValueError('Для задания нужна матрица 4×4')
    result=np.empty((2,2));details=[]
    for i in (1,2):
        for j in (1,2):
            win=a[i-1:i+2,j-1:j+2]
            seq=np.sort(win.flatten());val=seq[4]
            result[i-1,j-1]=val
            details.append({'row':i,'column':j,'window':win.astype(int).tolist(),
                            'sorted':seq.astype(int).tolist(),'median':float(val)})
    return result,details


def frequency_mask(n,max_sum=None,remove_dc=False,vertical_only=False):
    yy,xx=np.indices((n,n))
    mask=np.ones((n,n),dtype=np.uint8)
    if max_sum is not None: mask=(yy+xx<=max_sum).astype(np.uint8)
    if vertical_only: mask[:,1:]=0 # В обозначении методички F(x,y): y ≠ 0
    if remove_dc:mask[0,0]=0
    return mask


def hadamard_homework(a,b):
    if not(0<=int(a)<=9 and 0<=int(b)<=9):raise ValueError('a,b должны быть цифрами 0..9')
    i,j=np.indices((4,4));a,b=int(a),int(b)
    x=100+10*a-3*b+i*(a-5)-2*j*(b-3)+j*j-2*i*(i-2)
    h=transform_matrix('Адамар',4)
    out=h@x@h.T
    return x,out


# --- Общая математика аудиосигналов (используется вкладкой Audacity) ---
def resample_audio(samples, old_rate, new_rate):
    """Полифазная передискретизация при сохранении длительности и высоты тона."""
    from math import gcd
    from scipy.signal import resample_poly
    if old_rate == new_rate:
        return np.asarray(samples, dtype=np.float64).copy()
    d=gcd(int(old_rate),int(new_rate))
    return resample_poly(np.asarray(samples,dtype=np.float64),new_rate//d,old_rate//d,axis=0)


def audio_rms(a):
    a=np.asarray(a,dtype=np.float64)
    return float(np.sqrt(np.mean(a*a)))


def audio_difference_metrics(reference,candidate):
    import math
    n=min(len(reference),len(candidate))
    if n<=0:raise ValueError('Не хватает отсчётов для сравнения')
    a=np.asarray(reference[:n],dtype=np.float64)
    b=np.asarray(candidate[:n],dtype=np.float64)
    error=a-b
    r=audio_rms(a);e=audio_rms(error)
    level=20*math.log10(e) if e>0 else float('-inf')
    if r==0 and e==0:snr=float('nan')  # 0/0: отношение сигнал/ошибка не определено
    elif e==0:snr=float('inf')          # ненулевой эталон без ошибки
    elif r==0:snr=float('-inf')
    else:snr=20*math.log10(r/e)
    return {'rms_исходного':r,'rms_разности':e,'разность_dBFS':level,
            'SNR_dB':snr,
            'максимальная_ошибка':float(np.max(np.abs(error))),'отсчётов':n}
