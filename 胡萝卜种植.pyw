"""Desktop control panel for a single carrot planting run."""
import queue
import shutil
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

import carrot_core as core

GREEN="#143E32"
LIGHT="#F4F6EF"
MUTED="#576E62"
ORANGE="#E8752B"
FONT="Microsoft YaHei UI"


def carrot(canvas):
    canvas.create_polygon(10,15,19,10,27,16,25,24,6,38,fill="#FC9D43",smooth=True,splinesteps=15)
    for points in [(18,14,13,1,22,6,22,12),(21,13,31,0,33,6,25,15),(22,15,37,12,36,19,25,18)]:
        canvas.create_polygon(*points,fill="#A9DA88",smooth=True)
    canvas.create_line(13,19,17,21,fill="#FFDBA3",width=2)
    canvas.create_line(16,26,20,28,fill="#CE6026",width=2)


class App:
    def __init__(self,root):
        self.root=root
        self.events=queue.Queue()
        self.preview_lock=threading.Lock()
        self.latest_preview=None
        self.stop=threading.Event()
        self.busy=False
        self.closing=False
        self.adb=tk.StringVar(value=shutil.which("adb") or r"D:\Android\platform-tools\adb.exe")
        self.device=tk.StringVar(value=core.DEVICE)
        self.limit=tk.StringVar(value="全部空地")
        self.auto=tk.BooleanVar(value=True)
        self.rounds=tk.StringVar(value='10')
        self.status=tk.StringVar(value="正在读取农场画面…")
        self.state=tk.StringVar(value="准备连接")
        self.count=tk.StringVar(value="等待扫描")
        self.scale=2 if root.winfo_screenheight()>=860 and root.winfo_screenwidth()>900 else 3
        self.width=(1600+self.scale-1)//self.scale
        root.title("胡萝卜种植  ·  MuMu  |  正式版 4.0")
        root.configure(bg=LIGHT)
        root.resizable(False,False)
        root.option_add("*Font",(FONT,-14))
        root.protocol("WM_DELETE_WINDOW",self.close)
        style=ttk.Style()
        style.theme_use("clam")
        style.configure("TCombobox",padding=7,arrowsize=14,foreground=GREEN)
        style.map("TCombobox",fieldbackground=[("readonly","white")],selectbackground=[("readonly","white")],
                  selectforeground=[("readonly",GREEN)])
        header=tk.Frame(root,bg=GREEN,padx=19,pady=12)
        header.pack(fill="x")
        logo=tk.Canvas(header,width=40,height=40,bg=GREEN,highlightthickness=0)
        logo.pack(side="left")
        carrot(logo)
        tk.Label(header,text="胡萝卜种植",font=(FONT,-23,"bold"),bg=GREEN,fg="white").pack(side="left",padx=8)
        self.connect_btn=self.button(header,"连接设置",self.settings,"#2C5748","white")
        self.connect_btn.pack(side="right")
        tk.Label(header,textvariable=self.state,bg=GREEN,fg="#C2E3CD",font=(FONT,-13)).pack(side="right",padx=12)
        main=tk.Frame(root,bg=LIGHT,padx=20,pady=13)
        main.pack(fill="both")
        row=tk.Frame(main,bg=LIGHT)
        row.pack(fill="x",pady=(0,10))
        tk.Label(row,textvariable=self.count,bg=LIGHT,fg=GREEN,font=(FONT,-16,"bold")).pack(side="left")
        self.refresh=self.button(row,"重新扫描",lambda:self.start(False),"#DEEBDF",GREEN)
        self.refresh.pack(side="right")
        self.canvas=tk.Canvas(main,width=self.width,height=900//self.scale,bg="#203B32",highlightthickness=0)
        self.canvas.pack()
        self.canvas.create_text(self.width//2,135,text="请打开 MuMu 并进入自己的农场",font=(FONT,-18),fill="white")
        self.message=tk.Label(main,textvariable=self.status,bg=LIGHT,fg=GREEN,anchor="w",
                              justify="left",wraplength=self.width-12,font=(FONT,-14),height=2)
        self.message.pack(fill="x",pady=5)
        row=tk.Frame(main,bg=LIGHT)
        row.pack(fill="x")
        tk.Label(row,text="本轮种植",bg=LIGHT,fg=GREEN).pack(side="left")
        self.combo=ttk.Combobox(row,textvariable=self.limit,state="readonly",width=10,
                                 values=["全部空地"]+[f"最多 {i} 块" for i in range(1,17)])
        self.combo.pack(side="left",padx=(10,0))
        self.run=self.button(row,"开始循环",lambda:self.start(True),ORANGE,"#161E18",True)
        self.run.pack(side="right")
        self.halt=self.button(row,"停止",self.request_stop,"#E7EAE3",GREEN,True)
        self.halt.pack(side="right",padx=8)
        self.halt.configure(state="disabled")
        rrow=tk.Frame(main,bg=LIGHT)
        rrow.pack(fill='x',pady=(8,0))
        tk.Label(rrow,text='循环次数',bg=LIGHT,fg=GREEN).pack(side='left')
        self.round_entry=ttk.Entry(rrow,textvariable=self.rounds,width=8)
        self.round_entry.pack(side='left',padx=10)
        tk.Label(rrow,text='0 = 持续循环',bg=LIGHT,fg=MUTED).pack(side='left')
        self.cycle=tk.Checkbutton(main,text="种完自动两次浇水，整批成熟后再一键收获",variable=self.auto,
                                   bg=LIGHT,activebackground=LIGHT,fg=GREEN,selectcolor="white",
                                   anchor="w",font=(FONT,-14,"bold"))
        self.cycle.pack(fill="x",pady=(8,0))
        tk.Label(main,text="只用库存，达到循环次数即停。一键操作会影响全场符合条件的作物，运行中请勿切换画面。",
                 anchor="w",bg=LIGHT,fg=MUTED,font=(FONT,-12)).pack(fill="x",pady=(4,0))
        root.after(45,self.poll)
        root.after(80,lambda:self.start(False))

    @staticmethod
    def button(parent,text,cmd,bg,fg,big=False):
        return tk.Button(parent,text=text,command=cmd,bg=bg,fg=fg,activebackground="#BBD9B9",
                         activeforeground=GREEN,borderwidth=0,relief="flat",cursor="hand2",
                         padx=18 if big else 12,pady=9 if big else 5,font=(FONT,-15 if big else -13,"bold"))

    def settings(self):
        if self.busy:
            return
        pop=tk.Toplevel(self.root)
        pop.title("连接设置")
        pop.configure(bg=LIGHT,padx=18,pady=16)
        pop.resizable(False,False)
        pop.transient(self.root)
        pop.grab_set()
        exe=tk.StringVar(value=self.adb.get())
        port=tk.StringVar(value=self.device.get())
        def pick():
            path=filedialog.askopenfilename(parent=pop,filetypes=[("ADB","adb.exe")])
            if path:
                exe.set(path)
        def apply():
            self.adb.set(exe.get().strip())
            self.device.set(port.get().strip())
            pop.destroy()
            self.start(False)
        for i,(text,value) in enumerate([("ADB 路径",exe),("MuMu 地址",port)]):
            tk.Label(pop,text=text,fg=GREEN,bg=LIGHT).grid(row=i,column=0,sticky="w")
            ttk.Entry(pop,textvariable=value,width=40).grid(row=i,column=1,padx=10,pady=7)
        self.button(pop,"选择",pick,"#DFEAE1",GREEN).grid(row=0,column=2)
        self.button(pop,"连接并扫描",apply,GREEN,"white").grid(row=2,column=1,sticky="e",pady=(14,0))

    def set_busy(self,value):
        self.busy=value
        for b in (self.run,self.refresh,self.connect_btn,self.cycle,self.round_entry):
            b.configure(state="disabled" if value else "normal")
        self.halt.configure(state="normal" if value else "disabled")
        self.combo.configure(state="disabled" if value else "readonly")

    def start(self,plant):
        if self.busy or self.closing:
            return
        rounds=1
        if plant:
            try:
                rounds=int(self.rounds.get())
                if rounds<0 or (not self.auto.get() and rounds!=1):
                    raise ValueError()
            except ValueError:
                self.status.set('请输入非负整数，多轮运行必须开启自动浇水收获。')
                return
        self.set_busy(True)
        self.stop.clear()
        self.state.set("运行中" if plant else "扫描中")
        self.status.set("正在核对农场画面…")
        self.message.configure(fg=GREEN)
        device=core.Emulator(self.adb.get(),self.device.get(),self.stop)
        limit=self.combo.current() or 16
        auto=self.auto.get()
        last_preview=0.0
        last_frame=None
        def preview(im,force=False):
            nonlocal last_preview,last_frame
            last_frame=im
            page=core.screen(im)
            now=time.monotonic()
            if not force and now-last_preview<0.125:
                return
            last_preview=now
            points=[(i+1,*core.position(im,i)) for i in core.empty(im)]
            data=(im.preview(self.scale),page,points)
            with self.preview_lock:
                self.latest_preview=data
        def worker():
            try:
                device.connect()
                job=core.Farm(device,lambda s:self.events.put(("note",s)),preview)
                if not plant:
                    result=job.scan()
                elif not auto:
                    result=job.plant(limit,auto=False)
                else:
                    completed=0
                    while rounds==0 or completed<rounds:
                        device.check()
                        self.events.put(('round',f'第 {completed+1} 轮'))
                        started=time.perf_counter()
                        result=job.plant(limit,auto=True)
                        print(f'ROUND {completed+1} TOTAL: {time.perf_counter()-started:.3f}s | {result}',flush=True)
                        if not result.endswith('已一键浇水、收获，目标地块全部恢复为空地。'):
                            result=f'已完成 {completed} 轮，循环停止：'+result
                            break
                        completed+=1
                        if rounds==0 or completed<rounds:
                            self.events.put(('note','本轮收获完成，等待农场恢复 2 秒。'))
                            device.wait(2.0)
                        self.events.put(('note',f'已成功完成 {completed} 轮。'))
                    else:
                        result=f'已成功完成 {completed} 轮。'+result
                if last_frame is not None:
                    preview(last_frame,force=True)
                self.events.put(("done",result))
            except core.Stopped as e:
                self.events.put(("stopped",str(e)))
            except Exception as e:
                self.events.put(("error",str(e)))
            finally:
                device.close_ipc()
        threading.Thread(target=worker,daemon=True).start()

    def render(self,data,page,points):
        self.image=tk.PhotoImage(data=data,format="PPM")
        self.canvas.delete("all")
        self.canvas.create_image(0,0,image=self.image,anchor="nw")
        self.count.set(f"当前空地   {len(points)} / 16" if page=="home" else
                       "核对种子栏" if page=="seeds" else "等待农场主页")
        for num,x,y in points:
            x,y=x/self.scale,y/self.scale
            self.canvas.create_oval(x-11,y-11,x+11,y+11,outline="white",width=2,fill=GREEN)
            self.canvas.create_text(x,y,text=str(num),font=("Segoe UI",-12,"bold"),fill="white")

    def poll(self):
        while not self.events.empty():
            kind,data=self.events.get()
            if kind=='round':
                self.state.set(data)
                continue
            if kind=="preview":
                self.render(*data)
                continue
            self.status.set(data)
            if kind!="note":
                self.set_busy(False)
                self.message.configure(fg="#9A3420" if kind=="error" else GREEN)
                self.state.set({"done":"已连接","error":"请检查","stopped":"已停止"}[kind])
        with self.preview_lock:
            latest=self.latest_preview
            self.latest_preview=None
        if latest is not None:
            self.render(*latest)
        if self.closing and not self.busy:
            self.root.destroy()
        else:
            self.root.after(45,self.poll)

    def request_stop(self):
        self.stop.set()
        self.status.set("停止请求已收到，正在等待当前命令返回。")

    def close(self):
        self.closing=True
        self.request_stop()


def main():
    root=tk.Tk()
    if "--check" in sys.argv:
        # Read-only package test, including the actual Tk preview and device scan.
        root.withdraw()
        app=App(root)
        def check():
            if app.busy:
                root.after(100,check)
                return
            ok=app.state.get()=="已连接" and hasattr(app,"image")
            Path(sys.argv[sys.argv.index("--check")+1]).write_text(app.status.get(),encoding="utf-8")
            root.destroy()
            if not ok:
                raise SystemExit(1)
        root.after(450,check)
    else:
        App(root)
    root.mainloop()


if __name__=="__main__":
    main()
