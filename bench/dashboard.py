import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import time
import tkinter as tk
from tkinter import ttk

from bench.engine import Engine,Settings
from bench.serial_worker import ports
from bench.session import UnoSession
from bench.view import draw_machine,animation_rotation_ms
from bench.timing_preview import TimingPreview

ROOT=Path(__file__).resolve().parents[1]


def fit_window(root):
    """Fit inside the desktop work area, leaving room for window decorations."""
    left=top=0
    width,height=root.winfo_screenwidth(),root.winfo_screenheight()
    try:
        import ctypes
        from ctypes import wintypes
        area=wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030,0,ctypes.byref(area),0):
            left,top=area.left,area.top
            width=min(width,area.right-area.left)
            height=min(height,area.bottom-area.top)
    except (AttributeError,OSError):
        pass
    width=min(1160,max(320,width-32))
    height=min(900,max(300,height-80))
    root.geometry(f"{width}x{height}+{left+12}+{top+12}")
    root.minsize(min(760,width),min(480,height))


def logger():
    log=logging.getLogger("parallel-bench")
    if not log.handlers:
        (ROOT/"logs").mkdir(exist_ok=True)
        handler=RotatingFileHandler(ROOT/"logs"/"bench.log",maxBytes=1000000,backupCount=3,encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        log.addHandler(handler);log.setLevel(logging.INFO)
    return log


class Dashboard:
    def __init__(self,root):
        self.root=root;self.engine=Engine();self.uno=UnoSession()
        self.settings=Settings();self.last=time.monotonic();self.fraction=0.0
        self.timer=None;self.error="";self.last_state=None;self.log=logger()
        self.preview_window=None
        root.title("Parallel Machine Bench — motor outputs locked OFF")
        fit_window(root)
        style=ttk.Style(root);style.theme_use("clam")
        style.configure("TLabel",font=("Segoe UI",10))
        style.configure("TButton",padding=6)
        shell=ttk.Frame(root,padding=(10,8));shell.pack(fill="both",expand=True)
        shell.rowconfigure(0,weight=1);shell.columnconfigure(0,weight=1)
        self.body_canvas=tk.Canvas(shell,highlightthickness=0,borderwidth=0)
        self.body_canvas.grid(row=0,column=0,sticky="nsew")
        scroll=ttk.Scrollbar(shell,orient="vertical",command=self.body_canvas.yview)
        scroll.grid(row=0,column=1,sticky="ns")
        self.body_canvas.configure(yscrollcommand=scroll.set)
        main=ttk.Frame(self.body_canvas,padding=(8,6))
        self.body_window=self.body_canvas.create_window(0,0,window=main,anchor="nw")
        self.wrap_labels=[]
        self.wheel_delta=0
        main.bind("<Configure>",lambda event:self.body_canvas.configure(scrollregion=self.body_canvas.bbox("all")))
        self.body_canvas.bind("<Configure>",self.resize_body)
        root.bind("<MouseWheel>",self.scroll_mouse,add="+")
        def wrapped(parent,**kwargs):
            label=ttk.Label(parent,wraplength=700,**kwargs)
            self.wrap_labels.append(label)
            return label
        wrapped(main,text="BAG MACHINE • CONTROL",font=("Segoe UI",20,"bold")).pack(anchor="w")
        self.output_banner=wrapped(main,text="PHYSICAL OUTPUTS LOCKED OFF — motor labels below are logical commands, not measured motion.",foreground="#a33120")
        self.output_banner.pack(anchor="w",pady=(3,10))
        connection=ttk.LabelFrame(main,text="Connection",padding=9);connection.pack(fill="x")
        self.source=tk.StringVar(value="Laptop")
        self.source_box=ttk.Combobox(connection,textvariable=self.source,values=("Laptop","Arduino USB"),state="readonly",width=15)
        self.source_box.grid(row=0,column=0,sticky="w",padx=(0,8),pady=3)
        self.port=tk.StringVar()
        self.port_box=ttk.Combobox(connection,textvariable=self.port,width=15)
        self.port_box.grid(row=0,column=1,sticky="w",padx=(0,8),pady=3)
        self.refresh_button=ttk.Button(connection,text="Refresh ports",command=self.refresh_ports)
        self.refresh_button.grid(row=0,column=2,sticky="w",pady=3)
        self.connect_button=ttk.Button(connection,text="Connect",command=self.connect)
        self.connect_button.grid(row=1,column=0,sticky="w",pady=3)
        self.disconnect_button=ttk.Button(connection,text="Disconnect",command=self.disconnect)
        self.disconnect_button.grid(row=1,column=1,sticky="w",pady=3)
        self.connection_label=wrapped(main,text="")
        self.connection_label.pack(anchor="w",pady=5)
        config=ttk.LabelFrame(main,text="Production timing",padding=10)
        self.config_frame=config
        config.pack(fill="x",pady=5)
        self.advanced_frame=ttk.LabelFrame(main,text="Advanced / diagnostics",padding=10)
        self.variables={};self.inputs=[];self.field_frames={};self.field_hints=[];self.field_titles={};self.hint_map={}
        fields=(
            ("hold","Pasting hold (s)","2","Switch click aana nikkura neram."),
            ("delay","Feed start delay (s)","0.5","Crank restart-ku piragu feed start aagura delay."),
            ("feed","Feed run time (s)","1","Feed odum neram. Mudinjaalum crank continue aagum."),
            ("revolution","Animation travel at 70% (s)","2.4","70% crank-la movement estimate; hold time serkkavendaam. Preview mattum."),
            ("timeout","Switch wait limit (s)","30","Intha nerathukkulla click illana motors stop."),
            ("target","Cycles to finish","50","Initial priming-ai thavirthu mudikka vendiya cycles."),
            ("switch_guard","Lower repeat ignore (s)","1.0","Crank mela kilambina piragu lower repeat ignore neram. 0 = OFF; max 1 s. Upper ignore = 1.5 s."),
        )
        positions={"hold":(config,0,0),"delay":(config,0,1),"feed":(config,0,2),
                   "target":(config,1,0),"timeout":(self.advanced_frame,0,0),"revolution":(self.advanced_frame,0,1),"switch_guard":(config,2,0)}
        for name,title,initial,hint in fields:
            parent,row,col=positions[name]
            group=ttk.Frame(parent,padding=(5,3))
            group.grid(row=row,column=col,sticky="nsew",pady=3)
            parent.columnconfigure(col,weight=1)
            self.field_frames[name]=group
            title_label=ttk.Label(group,text=title,font=("Segoe UI",10,"bold"));title_label.pack(anchor="w");self.field_titles[name]=title_label
            value=tk.StringVar(value=initial);self.variables[name]=value
            entry=ttk.Entry(group,textvariable=value,width=13)
            entry.pack(fill="x",pady=4);self.inputs.append(entry)
            if name=="switch_guard":self.guard_input=entry
            label=ttk.Label(group,text=hint,wraplength=190)
            label.pack(anchor="w");self.field_hints.append(label)
            self.hint_map[name]=label
            if name=="switch_guard":self.guard_hint=label
        self.feed_enabled=tk.BooleanVar(value=True)
        speed_group=ttk.Frame(config,padding=(5,3))
        speed_group.grid(row=1,column=1,sticky="nsew",pady=3)
        ttk.Label(speed_group,text="Feed speed (%)",font=("Segoe UI",10,"bold")).pack(anchor="w")
        self.feed_speed=tk.StringVar(value="100")
        self.speed_input=ttk.Spinbox(speed_group,from_=1,to=100,increment=5,textvariable=self.feed_speed,width=13)
        self.speed_input.pack(fill="x",pady=4)
        self.speed_hint=ttk.Label(speed_group,text="Feed vegam. Stop panni maathi, next Start-la apply aagum.",wraplength=190)
        self.speed_hint.pack(anchor="w");self.field_hints.append(self.speed_hint)
        crank_group=ttk.Frame(config,padding=(5,3))
        crank_group.grid(row=1,column=2,sticky="nsew",pady=3)
        ttk.Label(crank_group,text="Crank speed (%)",font=("Segoe UI",10,"bold")).pack(anchor="w")
        self.crank_speed=tk.StringVar(value="70")
        self.crank_speed_input=ttk.Spinbox(crank_group,from_=1,to=100,increment=5,textvariable=self.crank_speed,width=13)
        self.crank_speed_input.pack(fill="x",pady=4)
        self.crank_speed_hint=ttk.Label(crank_group,text="Crank vegam (% PWM). Next Start-la apply aagum.",wraplength=190)
        self.crank_speed_hint.pack(anchor="w");self.field_hints.append(self.crank_speed_hint)
        self.feed_enable_check=ttk.Checkbutton(config,text="Enable feed motor — second driver connected",variable=self.feed_enabled,command=self.render)
        self.feed_enable_check.grid(row=3,column=0,columnspan=3,sticky="w",padx=5,pady=(7,3))
        self.feed_hint=wrapped(config,text="Feed can run in parallel with the crank. Switch hold and Stop turn both OFF.")
        self.feed_hint.grid(row=4,column=0,columnspan=3,sticky="w",padx=5,pady=3)
        self.sensor_mode=tk.StringVar(value="SWITCH")
        self.mode_box=ttk.Combobox(self.advanced_frame,textvariable=self.sensor_mode,values=("AUTO","SWITCH"),state="readonly",width=13)
        self.mode_box.grid(row=1,column=0,sticky="w",padx=5)
        wrapped(self.advanced_frame,text="AUTO = laptop preview. Real motor firmware always uses SWITCH (Uno D2).").grid(row=2,column=0,columnspan=2,sticky="w",padx=5,pady=5)
        self.advanced_open=False
        self.advanced_button=ttk.Button(config,text="Show advanced",command=self.toggle_advanced)
        self.advanced_button.grid(row=5,column=0,sticky="w",padx=5,pady=5)
        self.preview_button=ttk.Button(config,text="Legacy timing preview",command=self.open_preview)
        self.preview_button.grid(row=5,column=1,sticky="w",padx=5,pady=5)
        self.save_button=ttk.Button(config,text="Save settings",command=self.save)
        self.save_button.grid(row=5,column=2,sticky="e",padx=5,pady=5)
        # Commands and current errors stay visible even when the body is scrolled.
        actions=ttk.Frame(shell);actions.grid(row=1,column=0,columnspan=2,sticky="ew",pady=(8,0))
        self.buttons={}
        for col,name in enumerate(("START","STOP","PAUSE","RESUME","RESET","ESTOP")):
            button=ttk.Button(actions,text="Simulate E-stop" if name=="ESTOP" else name.title(),command=lambda n=name:self.action(n))
            button.grid(row=0,column=col,sticky="w",padx=(0,5));self.buttons[name]=button
        self.lower_input=tk.BooleanVar(value=False)
        self.switch_check=ttk.Checkbutton(actions,text="Laptop lower switch pressed",variable=self.lower_input)
        self.switch_check.grid(row=1,column=0,columnspan=6,sticky="w",pady=4)
        self.state_label=wrapped(main,font=("Segoe UI",15,"bold"));self.state_label.pack(anchor="w",pady=5)
        self.count_label=wrapped(main);self.count_label.pack(anchor="w",pady=3)
        self.progress=ttk.Progressbar(main,maximum=100);self.progress.pack(fill="x",pady=5)
        self.canvas=tk.Canvas(main,bg="#102638",height=340,highlightthickness=0)
        self.canvas.pack(fill="both",expand=True,pady=7)
        self.message_label=wrapped(actions,text="");self.message_label.grid(row=2,column=0,columnspan=6,sticky="w",pady=3)
        self.sequence_label=wrapped(main,text="");self.sequence_label.pack(anchor="w")
        self.footer_label=wrapped(main,text="One BTS7960 module controls one motor independently. Two motors need two suitable channels. No heater control.")
        self.footer_label.pack(anchor="w",pady=3)
        self.settings=self.read_settings()
        self.load();self.engine.configure(self.settings);self.refresh_ports();self.render()
        self.log.info("APP_OPEN outputs_locked=1")
        self.crank_profile_initialized=False
        root.protocol("WM_DELETE_WINDOW",self.close)
        self.timer=root.after(25,self.tick)

    def resize_body(self,event):
        self.body_canvas.itemconfigure(self.body_window,width=event.width)
        for label in self.wrap_labels:
            label.configure(wraplength=max(200,event.width-70))
        for label in self.field_hints:
            label.configure(wraplength=max(140,min(260,(event.width-100)//3)))

    def toggle_advanced(self):
        self.advanced_open=not self.advanced_open
        if self.advanced_open:self.advanced_frame.pack(fill="x",pady=5,after=self.config_frame)
        else:self.advanced_frame.pack_forget()
        self.advanced_button.configure(text="Hide advanced" if self.advanced_open else "Show advanced")

    def scroll_mouse(self,event):
        if event.widget.winfo_class()=="TCombobox":return
        bounds=self.body_canvas.bbox("all")
        if not bounds or bounds[3]<=self.body_canvas.winfo_height():return
        self.wheel_delta+=event.delta
        units=int(self.wheel_delta/120)
        self.wheel_delta-=units*120
        if units:self.body_canvas.yview_scroll(-units,"units")

    def open_preview(self):
        if self.preview_window and self.preview_window.window.winfo_exists():
            self.preview_window.window.lift()
            return
        self.preview_window=TimingPreview(self.root,lambda:self.read_settings(mode_override="SWITCH"))

    def read_settings(self,mode_override=None):
        try:
            value={name:(int(var.get()) if name=="target" else round(float(var.get())*1000)) for name,var in self.variables.items()}
            settings=Settings(**value,mode=mode_override or self.sensor_mode.get(),feed_enabled=self.feed_enabled.get(),feed_speed=int(self.feed_speed.get()),crank_speed=int(self.crank_speed.get()));settings.validate();return settings
        except (ValueError,OverflowError):
            raise ValueError("Use numeric seconds/counts and whole motor speeds 1–100%. Check feed timing and switch wait limit.") from None

    def load(self):
        try:
            data=json.loads((ROOT/"settings.json").read_text(encoding="utf-8"))
            data.setdefault("switch_guard",1000)
            settings=Settings(**data);settings.validate()
            for name,var in self.variables.items():var.set(str(getattr(settings,name) if name=="target" else getattr(settings,name)/1000))
            self.sensor_mode.set(settings.mode);self.feed_enabled.set(settings.feed_enabled);self.settings=settings
            self.feed_speed.set(str(settings.feed_speed))
            self.crank_speed.set(str(settings.crank_speed))
        except FileNotFoundError:pass
        except (ValueError,TypeError,OSError):self.error="Saved settings could not be loaded; defaults used."

    def save(self):
        try:
            from dataclasses import asdict
            value=self.read_settings()
            path=ROOT/"settings.json";temporary=path.with_suffix(".json.tmp")
            temporary.write_text(json.dumps(asdict(value),indent=2),encoding="utf-8");temporary.replace(path)
            self.error="Settings saved. No automatic start."
        except (ValueError,OSError) as error:self.error=str(error)
        self.render()

    def refresh_ports(self):
        try:
            found=ports();self.port_box["values"]=[name for name,_ in found]
            if found and (not self.port.get() or (len(found)==1 and self.port.get() not in [name for name,_ in found])):self.port.set(found[0][0])
        except Exception as error:self.error=f"Port discovery failed: {error}"

    def connect(self):
        if self.engine.busy:return
        try:
            if not self.port.get().strip():raise ValueError("Select or type the actual COM port, then Connect.")
            self.source.set("Arduino USB");self.error="";self.crank_profile_initialized=False;self.uno.connect(self.port.get().strip())
            self.log.info("CONNECT port=%s",self.port.get())
        except (ValueError,OSError) as error:self.error=str(error)
        self.render()

    def disconnect(self):
        self.uno.disconnect();self.log.info("DISCONNECT");self.render()

    def remote(self):return self.source.get()=="Arduino USB"

    def status(self):
        base=Engine(self.settings).snapshot()
        if self.remote():
            base.update(self.uno.status or {})
            return base
        return self.engine.snapshot()

    def action(self,name):
        self.update_time()
        try:
            self.error=""
            if name=="START":
                self.settings=self.read_settings()
                if self.remote():self.uno.start_job(self.settings)
                else:
                    self.engine.configure(self.settings);self.engine.start(self.lower_input.get())
            elif self.remote():self.uno.action(name)
            elif name=="ESTOP":self.engine.fault("ESTOP")
            else:getattr(self.engine,name.lower())()
            self.log.info("COMMAND %s source=%s settings=%s",name,self.source.get(),self.settings)
        except (ValueError,RuntimeError) as error:
            self.error=str(error);self.log.warning("COMMAND_REJECTED %s %s",name,error)
        self.render()

    def update_time(self):
        now=time.monotonic();delta=(now-self.last)*1000+self.fraction;self.last=now
        whole=int(delta);self.fraction=delta-whole
        if not self.remote():self.engine.advance(whole,self.lower_input.get())
        self.uno.poll()

    def render(self):
        s=self.status();state=s["state"]
        physical=self.remote() and self.uno.profile in ("CRANK_BENCH","PARALLEL_BENCH")
        dual=physical and self.uno.profile=="PARALLEL_BENCH"
        sequential=dual and self.uno.upper_supported
        self.root.title("Bag Machine — crank + feed motors" if dual else ("Bag Machine — crank motor" if physical else "Bag Machine — laptop preview"))
        self.buttons["ESTOP"].configure(text="Motor stop (fault)" if physical else "Simulate E-stop")
        if physical and self.uno.ready and not self.crank_profile_initialized:
            self.sensor_mode.set("SWITCH")
            # Keep the operator's saved timing/feed selection on connection.
            # Connect itself never starts a motor; SET is applied on START.
            if dual and not self.uno.feed_speed_supported:self.feed_speed.set("50")
            if not self.uno.crank_speed_supported:self.crank_speed.set("50")
            self.crank_profile_initialized=True
        self.output_banner.configure(text="REAL MOTORS — crank D5–D8, optional feed D9–D12. Feed is enabled only when checked below." if dual else ("REAL CRANK MOTOR — feed unavailable with this firmware. Existing crank test still works." if physical else "LAPTOP PREVIEW — no motor outputs."))
        if sequential:self.output_banner.configure(text="TWO-SWITCH CONTROL — lower D2 / upper D8. Both crank enables D7. Feed runs with crank OFF.")
        elif not physical:self.output_banner.configure(text="LEGACY LAPTOP PREVIEW — single-switch parallel example; no motor outputs. Does not model the new upper-switch cycle.")
        self.field_titles['delay'].configure(text='Upper settle (s)' if sequential else 'Feed start delay (s)')
        self.hint_map['delay'].configure(text='Upper confirmed; crank OFF; wait before feeding (minimum 0.1s).' if sequential else 'Crank restart-ku piragu feed start aagura delay.')
        self.hint_map['feed'].configure(text='Feed with crank OFF. Timer finishes, then crank starts.' if sequential else 'Feed odum neram. Mudinjaalum crank continue aagum.')
        self.hint_map['target'].configure(text='Counts each completed lower-position sealing hold.' if sequential else 'Initial priming-ai thavirthu mudikka vendiya cycles.')
        self.sequence_label.configure(text='Upper → settle → timed feed (crank OFF) → crank down → lower hold → crank up.' if sequential else 'Legacy example: lower hold → parallel feed/crank. New upper-switch control requires the current Uno firmware.')
        self.preview_button.configure(state='disabled' if sequential else 'normal')
        if self.remote() and not physical:
            self.output_banner.configure(text="ARDUINO NOT CONNECTED — select the current COM port and Connect.")
        if physical:self.field_frames["revolution"].grid_remove()
        else:self.field_frames["revolution"].grid()
        self.feed_hint.configure(text="Feed wiring: RPWM D9 / LPWM D10 / R_EN D11 / L_EN D12. Enable only after wiring the second driver." if dual else ("Current firmware supports crank only. Upload the current sketch to add feed." if physical else "Preview timings only; no Arduino outputs."))
        if sequential:self.feed_hint.configure(text='Feed permission requires upper switch held and lower released. Loss of clearance stops both commands and alarms.')
        if sequential and self.uno.upper_latch_supported:
            self.feed_hint.configure(text='Main controller: keep upper switch held during settle/feed; lower must stay released. Crank stays OFF during feed.')
        connected=self.uno.worker is not None
        busy=state in Engine.ACTIVE+("OPEN","FEED","RAISE") or self.uno.after_set or any(v[0]=="START" for v in self.uno.pending.values())
        available=not self.remote() or self.uno.ready
        self.source_box.configure(state="disabled" if busy or connected else "readonly")
        self.mode_box.configure(state="disabled" if busy or physical else "readonly")
        self.connect_button.configure(state="disabled" if busy or connected else "normal")
        self.disconnect_button.configure(state="normal" if connected else "disabled")
        self.port_box.configure(state="disabled" if connected or busy else "normal")
        self.refresh_button.configure(state="disabled" if connected else "normal")
        for index,field in enumerate(self.inputs):
            field.configure(state="disabled" if busy or (physical and (index==3 or (index in (1,2) and (not dual or not self.feed_enabled.get())))) else "normal")
        self.feed_enable_check.configure(state="disabled" if busy or (physical and not dual) else "normal")
        speed_available=not physical or (dual and self.uno.feed_speed_supported)
        self.speed_input.configure(state="normal" if not busy and speed_available and self.feed_enabled.get() else "disabled")
        self.speed_hint.configure(text="Feed vegam (% PWM). Stop panni maathi, next Start-la apply aagum." if speed_available else "Upload the updated Arduino sketch to enable feed-speed control.")
        crank_speed_available=not physical or (dual and self.uno.crank_speed_supported)
        guard_available=not self.remote() or (dual and self.uno.switch_guard_supported)
        self.guard_input.configure(state="normal" if not busy and guard_available else "disabled")
        self.guard_hint.configure(text="Crank restart pinnaadi repeat clicks ignore neram. 0 = OFF; max 1 s." if guard_available else "Upload current sketch to enable switch repeat ignore.")
        self.crank_speed_input.configure(state="normal" if not busy and crank_speed_available else "disabled")
        self.crank_speed_hint.configure(text="Crank vegam (% PWM). Stop panni maathi, next Start-la apply aagum." if crank_speed_available else "Upload the updated Arduino sketch to enable crank-speed control.")
        self.save_button.configure(state="disabled" if busy else "normal")
        enable={"START":available and not busy and state!="ERROR", "STOP":available and busy,
                "PAUSE":available and state in ("SEEK","HOLD","RUN","OPEN","FEED","RAISE"),"RESUME":available and state=="PAUSED",
                "RESET":available,"ESTOP":available and state!="ERROR"}
        for name,button in self.buttons.items():button.configure(state="normal" if enable[name] else "disabled")
        self.switch_check.configure(state="normal" if not self.remote() and self.sensor_mode.get()=="SWITCH" else "disabled")
        self.connection_label.configure(text=self.uno.message if self.remote() else "Laptop-only bench simulation; Arduino connection not required")
        self.state_label.configure(text=f"{state}   |   Feed command: {'ON' if s['feed'] else 'OFF'}   |   Crank command: {'ON' if s['crank'] else 'OFF'}")
        detail=f"Feed run: {s['feed_elapsed']/1000:.2f} s | Feed: {s.get('feed_speed',50)}% | Crank: {s.get('crank_speed',50)}%" if dual else ("CRANK PWM: 50% • Feed not connected" if physical else f"Feed timer: {s['feed_elapsed']/1000:.2f} s")
        if not self.remote() or self.uno.switch_guard_supported:detail+=f" | Ignored clicks: {s.get('ignored_switch',0)}"
        self.count_label.configure(text=f"Cycles finished: {s['completed']} / {s['target']}     Switch: {'PRESSED' if s['lower'] else 'released'}     {detail}")
        if sequential:self.count_label.configure(text=f"Bags: {s['completed']} / {s['target']} | Lower: {s['lower']} | Upper: {s.get('upper',0)} | {detail}")
        if sequential and self.uno.upper_latch_supported:self.count_label.configure(text=f"Bags: {s['completed']} / {s['target']} | Lower: {s['lower']} | Upper: {s.get('upper',0)} | Top ref: {s.get('upper_latched',0)} | {detail}")
        self.progress["value"]=100*s["completed"]/max(1,s["target"])
        draw_machine(self.canvas,s,self.settings,rotation_ms=animation_rotation_ms(self.settings,s.get('crank_speed',self.settings.crank_speed)) if physical else None)
        normal="Initial lower-switch seek and priming hold are excluded from the test-cycle count."
        if state=="RUN":normal="Crank continues independently. Feed uses its own delay and runtime."
        if state=="HOLD":normal=f"Hold timer: {max(0,self.settings.hold-s['elapsed'])/1000:.1f} s left. Both logical motor commands OFF."
        if state=="COMPLETE":normal="Target test cycles completed; both commands OFF. Start always begins a new job."
        if physical and not dual:
            if state=="RUN":normal="Crank motor running. Click the lower switch to stop drive for the hold; release it within 1 s after restart."
            elif state=="HOLD":normal=f"Crank drive OFF for {max(0,self.settings.hold-s['elapsed'])/1000:.1f} s. Restarts after hold; shaft can coast."
            elif state in ("IDLE","STOPPED"):normal="One crank motor ready. Start runs the motor; hand-click D2 switch to begin the hold. Stop disables drive."
        if dual:
            if state=="RUN":
                if not s.get("feed_enabled",0):normal="Crank running. Feed disabled; enable feed before the next job to use the second motor."
                elif s['feed']:normal=f"Both motors running. Feed stops after {self.settings.feed/1000:g} s; crank keeps running."
                elif s['elapsed']<self.settings.delay:normal=f"Crank restarted. Feed starts in {max(0,self.settings.delay-s['elapsed'])/1000:.1f} s."
                else:normal="Feed finished; crank continues. Next switch click starts the pasting hold."
            elif state=="HOLD":normal=f"Both motors OFF. Pasting hold: {max(0,self.settings.hold-s['elapsed'])/1000:.1f} s left."
        if sequential:
            normal={'SEEK':'Finding a fresh upper-switch click. Feed OFF; startup turn is not counted.',
                    'OPEN':'Upper reference confirmed. Both commands OFF while head settles.',
                    'FEED':f"Feed only: {s['feed_elapsed']/1000:.2f}s elapsed. Crank OFF until feed timer finishes.",
                    'RUN':'Feed OFF. Crank moving toward lower switch.',
                    'HOLD':'Both commands OFF for sealing. Count increments after the hold.',
                    'RAISE':'Feed OFF. Crank moving toward upper switch.',
                    'IDLE':'Two switches ready. START first seeks a fresh upper reference.'}.get(state,normal)
            if self.uno.upper_latch_supported and state in ('OPEN','FEED'):normal+=' Upper switch must stay held through settle/feed.'
        fault_help={"FEED_WINDOW":"Switch returned before feeding finished. Both motors stopped. Shorten feed timing; Reset before retrying.","LOWER_TIMEOUT":"Switch wait limit reached. Motors stopped; check the switch, then Reset.","SWITCH_STUCK":"Switch is still pressed after restart. Release it, then Reset."}
        fault_help.update({'UPPER_LOST':'Upper clearance lost. Both commands OFF. Check switch mounting and head coast before resetting.',
                           'UPPER_TIMEOUT':'Upper switch was not reached. Feed stayed OFF; check upper wiring/position.',
                           'UPPER_STUCK':'Upper switch did not release before lower travel timed out.',
                           'SWITCH_CONFLICT':'Upper and lower signals conflict. Both commands OFF; check wiring.',
                           'SWITCH_SEQUENCE':'Unexpected switch order. Both commands OFF; inspect switches before Reset.',
                           'OUTPUT_CONFLICT':'Motor-command conflict detected. Both commands OFF.'})
        if self.uno.upper_latch_supported:fault_help['UPPER_LOST']='Stored upper reference is invalid. Both commands OFF; inspect and reset before a fresh reference.'
        if state=="ERROR" and s['fault'] in fault_help:normal=fault_help[s['fault']]
        message=self.error or (self.uno.error if self.remote() else "") or (normal if state=="ERROR" and s["fault"] in fault_help else (f"Fault: {s['fault']} — resolve and Reset intentionally." if state=="ERROR" else normal))
        self.message_label.configure(text=message,foreground="#a33120" if state=="ERROR" or self.error else "#20394b")
        key=(self.source.get(),state,s.get("fault"))
        if key!=self.last_state:
            self.log.info("STATE source=%s state=%s completed=%s fault=%s",self.source.get(),state,s["completed"],s["fault"]);self.last_state=key

    def tick(self):
        self.update_time();self.render();self.timer=self.root.after(25,self.tick)

    def close(self):
        if self.preview_window and self.preview_window.window.winfo_exists():self.preview_window.close()
        self.engine.stop();self.uno.disconnect()
        if self.timer is not None:self.root.after_cancel(self.timer)
        self.log.info("APP_CLOSE");self.root.destroy()
