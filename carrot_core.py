"""Use a single local MuMu instance to plant inventory carrots on visible empty tiles."""
import itertools
import json
import re
import struct
import subprocess
import time
from pathlib import Path

DEVICE = "127.0.0.1:16384"
W, H = 1600, 900
PLOTS = ((803,188), (625,265),(985,266), (450,345),(806,347),(1166,349),
         (269,425),(628,427),(989,431),(1351,434), (453,507),(811,510),(1173,514),
         (636,588),(995,593),(816,673))

REFERENCE=json.loads(Path(__file__).with_name("carrot.json").read_text("utf-8"))
CARROT=bytes.fromhex(REFERENCE["carrot"])
OFFSETS=[(dx,dy) for dy in range(-14,28,3) for dx in range(-29,16,3)
         if dy<17 or dx<2]

class Frame:
    def __init__(self, data):
        if len(data)<12:
            raise RuntimeError("模拟器没有返回完整画面，请重新连接。")
        w,h,fmt=struct.unpack_from("<III",data)
        if (w,h)!=(W,H):
            raise RuntimeError(f"收到 {w}×{h}。请将 MuMu 游戏画面设为横屏 1600×900。")
        skip=len(data)-W*H*4
        if fmt not in (1,2) or skip not in (12,16):
            raise RuntimeError("无法读取 MuMu 的 RGBA 截图。")
        self.data=data[skip:]

    def pixel(self,x,y):
        k=4*(y*W+x)
        return self.data[k:k+3]

    def preview(self,scale=2):
        pixels = bytearray()
        for y in range(0,H,scale):
            row=self.data[y*W*4:(y+1)*W*4]
            out=bytearray(3*((W+scale-1)//scale))
            for i in range(3):
                out[i::3]=row[i::4*scale]
            pixels.extend(out)
        return f"P6\n{(W+scale-1)//scale} {(H+scale-1)//scale}\n255\n".encode()+pixels



def score(im,key,dx=0,dy=0,skip=1):
    dots=REFERENCE[key][::skip]
    hits=0
    for x,y,r,g,b in dots:
        a,c,d=im.pixel(x+dx,y+dy)
        hits+=abs(a-r)+abs(c-g)+abs(d-b)<62
    return hits/len(dots)


def position(im,i):
    x,y=PLOTS[i]
    dx,dy=im.offset
    return x+dx,y+dy


def align(im,seed_bar):
    # The camera pans when entering a field and when the bottom drawer opens.
    base=-50 if seed_bar else 0
    trial=max(((score(im,"fence",dx,dy,7),dx,dy)
               for dx in range(-36,37,4) for dy in range(base-40,base+41,4)))
    if trial[0]<.66:
        return False
    _,x,y=trial
    fit,dx,dy=max((score(im,"fence",u,v),u,v) for u in range(x-3,x+4) for v in range(y-3,y+4))
    if fit<.73 or score(im,"board",dx,dy)<.48:
        return False
    im.offset=(dx,dy)
    return True


def screen(im):
    if not hasattr(im,"page"):
        im.page="other"
        if score(im,"seeds")>.88 and score(im,"close")>.82 and align(im,True):
            im.page="seeds"
        elif score(im,"buttons")>.88 and score(im,"tasks")>.82 and align(im,False):
            im.page="home"
    return im.page


def soil(im,i):
    x,y=position(im,i)
    hits=0
    # Ignore the bottom edge where the watering prompt on the next tile can overlap.
    for dy in (range(-12,22,4) if im.page=="seeds" else range(-15,10,3)):
        for dx in range(-10,11,4):
            r,g,b=im.pixel(x+dx,y+dy)
            hits+=abs(r-174-dy*.19)+abs(g-122-dy*.17)+abs(b-82-dy*.08)<28
    return hits/54


def empty(im):
    return [i for i in range(16) if soil(im,i)>=.95] if screen(im)=="home" else []


def selected(im,i):
    if screen(im)!="seeds" or soil(im,i)<.94:
        return False
    x,y=position(im,i)
    glow=0
    for dx in range(-120,121,20):
        for sign in (1,-1):
            for j in range(56,81,3):
                yy=y+sign*round(j-abs(dx)*.44)
                r,g,b=im.pixel(x+dx,yy)
                if r>=220 and g>=170 and r>b+100 and g>b+70:
                    glow+=1
                    break
    return glow>=10


def paper(rgb):
    r,g,b=rgb
    return 190<r<245 and 160<g<217 and 118<b<180 and 10<r-g<42 and 25<g-b<59


def bag_centers(im):
    for ok,group in itertools.groupby(range(W),lambda x:paper(im.pixel(x,755))):
        if ok:
            xs=list(group)
            x=round((xs[0]+xs[-1])/2)+3
            if 49<=len(xs)<=67 and 60<=x<=1540:
                yield x



def find_carrot(im):
    if screen(im)!="seeds":
        return None
    for x in bag_centers(im):
        # Exclude the quantity badge to support one or several hundred bags.
        pixels=b"".join(im.pixel(x+dx,791+dy) for dx,dy in OFFSETS)
        distance=sum(abs(a-b) for a,b in zip(pixels,CARROT))/len(pixels)
        orange=sum(1 for j in range(0,len(pixels),3)
                   if pixels[j]>220 and 91<pixels[j+1]<201 and pixels[j+2]<68)
        if distance<12 and orange>39:
            return x
    return None


def mask(im,box,test,step=2):
    left,top,right,bottom=box
    n=0
    for y in range(top,bottom,step):
        for x in range(left,right,step):
            n=(n<<1)|test(*im.pixel(x,y))
    return n


def gold(r,g,b):
    return r>=161 and g>=133 and b>65 and r>b+38


def distance(a,b):
    return (a^b).bit_count()/max(1,(a|b).bit_count())


def button_mask(im,y):
    return mask(im,(27,y-14,140,y+15),gold,2)


def buttons(im):
    # Both actions can occupy the same slot, or a second row.
    if screen(im)!='home':
        return {}
    refs={k:int(v,16) for k,v in REFERENCE["actions"].items()}
    result={}
    for y in [249]+list(range(156,630)):
        if y in result.values():
            continue
        if not all(48<r<124 and 24<g<96 and 20<b<88 and r>g
                   for r,g,b in (im.pixel(x,y+dy) for x in (15,153) for dy in (-18,0,18))):
            continue
        if not any(r>215 and g>164 and b>102 for r,g,b in
                   (im.pixel(x,y) for x in range(199,223,4))):
            continue
        m=button_mask(im,y)
        for k,ref in refs.items():
            if k not in result and distance(m,ref)<.28:
                result[k]=y
    return result


class Stopped(Exception):
    pass


class Emulator:
    def __init__(self, adb, device, stop):
        self.adb = adb
        self.device = device
        self.stop = stop

    def check(self):
        if self.stop.is_set():
            raise Stopped("已停止。已执行的游戏操作不会撤销。")

    def call(self,*args,host=False):
        self.check()
        cmd=[self.adb]+([] if host else ["-s",self.device])+list(args)
        try:
            p=subprocess.run(cmd,capture_output=True,timeout=9,
                             creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except OSError as e:
            raise RuntimeError("无法启动 ADB，请在连接设置里选择 adb.exe。") from e
        except subprocess.TimeoutExpired as e:
            raise RuntimeError("ADB 超时。请在游戏中确认结果，助手不会重试点击。") from e
        if p.returncode:
            msg=(p.stderr or p.stdout).decode("utf-8","replace").strip()
            raise RuntimeError("ADB 连接异常。"+msg[:140])
        self.check()
        return p.stdout

    def connect(self):
        if not re.fullmatch(r"(127\.0\.0\.1|localhost):[0-9]{1,5}",self.device):
            raise RuntimeError("请输入本机模拟器地址，如 127.0.0.1:16384。")
        self.call("connect",self.device,host=True)
        if self.call("get-state").strip()!=b"device":
            raise RuntimeError("未连接到 MuMu。请检查 ADB 端口。")
        self.foreground()

    def foreground(self):
        windows=self.call("shell","dumpsys","window")
        if not re.search(rb"mCurrentFocus=Window\{[^\r\n]*\bcom\.levelinfinite\.sgameGlobal(?:\.midaspay)?/",windows):
            raise RuntimeError("请在 MuMu 前台打开 HOK 国际服，进入自己的农场。")

    def open_ipc(self,header):
        import ctypes as c
        import os
        from pathlib import Path
        root=Path('D:/Program Files/Netease/MuMu')
        p=root/'nx_main/sdk/external_renderer_ipc.dll'
        cookie=os.add_dll_directory(str(p.parent))
        h=0
        try:
            lib=c.CDLL(str(p))
            lib.nemu_connect.argtypes=[c.c_wchar_p,c.c_int]
            lib.nemu_connect.restype=c.c_int
            lib.nemu_disconnect.argtypes=[c.c_int]
            lib.nemu_disconnect.restype=None
            cap=lib.nemu_capture_display
            cap.argtypes=[c.c_int,c.c_uint,c.c_int,c.POINTER(c.c_int),c.POINTER(c.c_int),c.POINTER(c.c_ubyte)]
            cap.restype=c.c_int
            h=lib.nemu_connect(str(root),0)
            if h<=0:
                raise RuntimeError('IPC connect failed')
            w=c.c_int()
            y=c.c_int()
            if cap(h,0,0,c.byref(w),c.byref(y),None)!=0 or (w.value,y.value)!=(1600,900):
                raise RuntimeError('IPC resolution mismatch')
            buf=(c.c_ubyte*(1600*900*4))()
            self._ipc=(lib,cookie,h,w,y,buf,header)
            print('IPC_READY: 1600x900',flush=True)
        except Exception:
            if h>0:
                lib.nemu_disconnect(h)
            cookie.close()
            raise

    def close_ipc(self):
        state=getattr(self,'_ipc',None)
        self._ipc=None
        if state is not None:
            try:
                state[0].nemu_disconnect(state[2])
            except Exception:
                pass
            try:
                state[1].close()
            except Exception:
                pass

    def frame(self):
        import ctypes as c
        self.check()
        if self.device!='127.0.0.1:16384' or getattr(self,'_ipc_disabled',False):
            return Frame(self.call('exec-out','screencap'))
        try:
            if getattr(self,'_ipc',None) is None:
                raw=self.call('exec-out','screencap')
                Frame(raw)
                header=raw[:-(1600*900*4)]
                if len(header)!=16:
                    raise RuntimeError('Unexpected screenshot header')
                self.open_ipc(header)
            lib,cookie,h,w,y,buf,header=self._ipc
            size=1600*900*4
            r=lib.nemu_capture_display(h,0,size,c.byref(w),c.byref(y),buf)
            if r!=0 or (w.value,y.value)!=(1600,900):
                raise RuntimeError('IPC capture failed')
            raw=bytes(buf)
            data=b''.join(raw[k:k+6400] for k in range(size-6400,-1,-6400))
            self.check()
            return Frame(header+data)
        except Stopped:
            raise
        except Exception as e:
            self.close_ipc()
            self._ipc_disabled=True
            print('IPC_FALLBACK:',e,flush=True)
            return Frame(self.call('exec-out','screencap'))

    def tap(self,x,y):
        print(f'TRACE_TAP: {x}, {y}',flush=True)
        self.foreground()
        self.call("shell","input","tap",str(x),str(y))


    def wait(self,seconds):
        if self.stop.wait(seconds):
            self.check()


class Farm:
    def __init__(self,device,note=print,preview=lambda im:None):
        self.dev=device
        self.note=note
        self.preview=preview

    def look(self,delay=0):
        self.dev.wait(delay)
        im=self.dev.frame()
        self.preview(im)
        return im


    def expect(self,page,delay=0):
        for n in range(32 if page=='seeds' else 5):
            im=self.look((max(delay,.25) if n==0 else .18) if page=='seeds' else (delay if n==0 else .24))
            if page=='seeds':
                print(f'TRACE_SEEDS: attempt={n+1}',screen(im),score(im,'seeds'),score(im,'close'),getattr(im,'offset',None),flush=True)
            if screen(im)==page:
                return im
        raise RuntimeError("未确认自己的农场主页，请关闭弹窗或种子栏。" if page=="home" else "未能确认种子栏，已停止。")

    def close_seeds(self):
        self.expect("seeds")
        self.dev.tap(1544,658)
        return self.expect("home",.63)

    def scan(self):
        im=self.expect("home")
        return f"已连接 MuMu，识别到 {len(empty(im))} 块空地。"

    def plant(self,limit=16,auto=False):
        if type(limit) is not int or not 1<=limit<=16:
            raise ValueError("种植上限为 1 至 16 块。")
        home=self.expect("home")
        pending=set(empty(home))
        goal=min(limit,len(pending))
        if not goal:
            return "没有识别到空地，未播种。"
        planted=set()
        menu=None
        started=time.monotonic()
        self.note(f"准备种植 {goal} 块胡萝卜，正在核对库存。")
        while pending and len(planted)<goal:
            if menu is None:
                pending.intersection_update(empty(home))
                if not pending:
                    break
                target=min(pending)
                home=self.expect('home',.35)
                if target not in empty(home):
                    raise RuntimeError('目标空地状态改变，已停止。')
                self.dev.tap(*position(home,target))
                try:
                    menu=self.expect('seeds',.30)
                except RuntimeError as e:
                    if str(e)!='未能确认种子栏，已停止。' :
                        raise
                    self.note('种子栏未打开，正在重新核对空地。')
                    home=self.expect('home',.8)
                    if target not in empty(home):
                        raise RuntimeError('目标地块已改变，取消重试。')
                    self.dev.tap(*position(home,target))
                    menu=self.expect('seeds',.8)
            candidates=[j for j in pending if selected(menu,j)]
            if len(candidates)!=1:
                raise RuntimeError("无法唯一确认高亮空地，请关闭种子栏再扫描。")
            i=candidates[0]
            x=find_carrot(menu)
            if x is None:
                self.note('正在重新确认胡萝卜种子库存。')
                for retry in range(3):
                    if retry<2:
                        menu=self.expect('seeds',.25)
                    else:
                        self.dev.wait(.25)
                        menu=Frame(self.dev.call('exec-out','screencap'))
                    if screen(menu)!='seeds' or [j for j in pending if selected(menu,j)]!=[i]:
                        raise RuntimeError('种子复查期间目标地块改变，已停止。')
                    x=find_carrot(menu)
                    if x is not None:
                        break
            if x is None:
                self.close_seeds()
                return f"已种 {len(planted)} 块，未找到更多胡萝卜。请确认种子在种子栏可见范围内。"
            # This frame is also the confirmation for the last tap. Never queue
            # blind clicks after stock depletes or the game closes the drawer.
            self.dev.tap(x,791)
            pending.remove(i)
            for n in range(10):
                after=self.look(.065 if n==0 else .09)
                if screen(after) not in ("seeds","home") or soil(after,i)>=.73:
                    continue
                if after.page=="home" or len(planted)+1==goal:
                    break
                if sum(selected(after,j) for j in pending)==1 or n>=3:
                    break
            else:
                raise RuntimeError(f"第 {i+1} 块种植结果不明确，已停止，不再点击。")
            planted.add(i)
            self.note(f"第 {i+1} 块已播种，完成 {len(planted)} / {goal}。")
            menu=None
            if after.page=="seeds":
                if len(planted)<goal and sum(selected(after,j) for j in pending)==1:
                    menu=after
                else:
                    home=self.close_seeds()
            else:
                home=after
        elapsed=time.monotonic()-started
        if planted.intersection(empty(home)):
            raise RuntimeError("复扫发现目标地块仍为空，已停止，未重复播种。")
        summary=f"已种 {len(planted)} 块胡萝卜，用时 {elapsed:.1f} 秒。"
        if not auto or len(planted)!=goal:
            return summary+f"剩余 {len(empty(home))} 块可见空地。"
        self.note(summary+"正在检查一键浇水。")
        return self.finish_cycle(planted,summary)

    def confirm_mature(self,targets,im):
        targets=set(targets)
        if not targets:
            return None
        hits={i:0 for i in targets}
        for k in range(24):
            if k:
                im=self.expect('home',(.15,.21,.27)[k%3])
            if targets.intersection(empty(im)):
                raise RuntimeError('多帧检测期间地块状态改变，已停止。')
            btn=buttons(im)
            if 'harvest' not in btn or 'water' in btn:
                return None
            for i in targets:
                if hits[i]<2 and has_hand(im,i):
                    hits[i]+=1
            if all(v>=2 for v in hits.values()): print('MATURE_MULTI',k+1,{i+1:v for i,v in hits.items()},flush=True)
            if all(v>=2 for v in hits.values()):
                return im
        return None

    def press_action(self,key,targets):
        action_start=time.perf_counter()
        print('ACTION_BEGIN',key,time.monotonic(),flush=True)
        label={"water":"一键浇水","harvest":"一键收获"}[key]
        # Verify immediately before pressing. Both actions can occupy one slot.
        im=self.expect("home")
        y=buttons(im).get(key)
        if y is None:
            raise RuntimeError(f"未确认「{label}」按钮，已停止，未点击。")
        if targets.intersection(empty(im)):
            raise RuntimeError(f"地块状态发生变化，本次未点击「{label}」。")
        if key=='harvest':
            for retry in range(3):
                im=self.confirm_mature(targets,im)
                if im is not None:
                    break
                if retry<2:
                    self.note('成熟验证暂未通过，正在重新检测。')
                    im=self.expect('home',.5)
            if im is None:
                raise RuntimeError('收获前多帧成熟验证失败，已停止。')
            y=buttons(im).get(key)
            if y is None:
                raise RuntimeError('收获按钮状态改变，已停止。')
        self.dev.tap(102,y)
        self.note(f"已点击「{label}」，正在确认结果。")
        for j in range(7):
            after=self.expect("home",.80 if j==0 else .27)
            if key not in buttons(after):
                print('ACTION_DONE',key,round(time.perf_counter()-action_start,3),'seconds',time.monotonic(),flush=True)
                return after
        raise RuntimeError(f"「{label}」按钮仍在，未重复点击，请在游戏中确认。")

    def finish_cycle(self,planted,summary):
        start=time.monotonic()
        for j in range(8):
            im=self.expect("home",.25)
            if "water" in buttons(im):
                self.press_action("water",planted)
                self.note("已完成第 1 次一键浇水，等待第 2 次浇水。")
                break
        else:
            raise RuntimeError(summary+"没有识别到一键浇水，已停止。")
        # The first ready tile enables the button. Wait for all target tiles.
        water_count=1
        last_update=0
        while True:
            im=self.expect("home",.45)
            elapsed=time.monotonic()-start
            if elapsed>=160:
                raise RuntimeError("等待第二次浇水或收获超时，已停止。请在游戏中查看作物状态。")
            if planted.intersection(empty(im)):
                raise RuntimeError("等待期间地块状态已改变，已停止，没有继续点击。")
            if water_count==1 and 'water' in buttons(im):
                self.press_action('water',planted)
                water_count=2
                self.note('已完成第 2 次一键浇水，等待全部成熟。')
                continue
            if water_count==2 and self.confirm_mature(planted,im) is not None:
                break
            if elapsed-last_update>=5:
                self.note(f"已浇水 {water_count}/2 次，等待 {len(planted)} 块胡萝卜成熟。已等 {int(elapsed)} 秒。")
                last_update=elapsed
        after=self.press_action("harvest",planted)
        for j in range(12):
            if planted.issubset(empty(after)):
                return summary+"已一键浇水、收获，目标地块全部恢复为空地。"
            after=self.expect("home",.44)
        count=len(planted.intersection(empty(after)))
        if planted and count==len(planted):
            return summary+'已一键浇水、收获，目标地块全部恢复为空地。'
        raise RuntimeError(f"已点击一键收获，确认 {count} / {len(planted)} 块恢复为空地。请在游戏中检查。")


def ready_to_harvest(im,planted):
    return bool(planted) and "harvest" in buttons(im) and all(has_hand(im,i) for i in planted)


def has_hand(im,i):
    # The can and the harvesting hand share the same bright gold disk.
    # Compare their white silhouettes, allowing for the animated vertical bob.
    x,y=position(im,i)
    hand=int(REFERENCE["hands"]["harvest"],16)
    water=int(REFERENCE["hands"]["water"],16)
    best_hand=best_water=1.0
    def white(r,g,b):
        return r>240 and g>211 and b>146
    for dx in (0,2,-2,4,-4,6,-6):
        for dy in (0,2,-2,4,-4,6,-6,8,-8):
            u=x+dx
            v=y-109+dy
            icon=mask(im,(u-25,v-18,u+25,v+18),white,2)
            best_hand=min(best_hand,distance(icon,hand))
            best_water=min(best_water,distance(icon,water))
    return best_hand<.30 and best_hand+.12<best_water
