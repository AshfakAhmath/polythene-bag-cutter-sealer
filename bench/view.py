"""Illustrative machine view; status flags are commands, not motor feedback."""
import math

ANIMATION_REFERENCE_SPEED=70


def animation_rotation_ms(settings,crank_speed=None):
    """Visual estimate: measured 2.4 s travel at 70% PWM, excluding hold."""
    speed=settings.crank_speed if crank_speed is None else crank_speed
    return settings.revolution*ANIMATION_REFERENCE_SPEED/speed


def motion_angle(phase,elapsed,rotation):
    if phase=="SEEK":return math.pi*min(1,max(0,elapsed/max(1,rotation/2)))
    if phase=="RUN":
        # One stroke cycle per real lower click. Do not draw another rotation
        # if the physical switch arrives a little later than the estimate.
        return math.pi+math.tau*min(1,max(0,elapsed/max(1,rotation)))
    return math.pi


def upper_motion_angle(phase,elapsed,rotation):
    if phase in ('OPEN','FEED'):return 0
    if phase=='RUN':return math.pi*min(1,max(0,elapsed/max(1,rotation/2)))
    if phase=='RAISE':return math.pi+math.pi*min(1,max(0,elapsed/max(1,rotation/2)))
    if phase=='SEEK':return math.tau*min(1,max(0,elapsed/max(1,rotation)))
    return math.pi


def draw_machine(canvas,status,settings,rotation_ms=None):
    canvas.delete("all")
    w,h=max(canvas.winfo_width(),600),max(canvas.winfo_height(),310)
    ink,quiet,green,orange="#dfedf7","#7894aa","#44d6af","#ffbe73"
    def text(x,y,value,fill=ink,anchor="center",size=10):
        canvas.create_text(x,y,text=value,fill=fill,anchor=anchor,font=("Segoe UI",size))
    phase=status["state"]
    elapsed=status.get("elapsed",0)
    rotation=settings.revolution if rotation_ms is None else rotation_ms
    if status.get('upper_control') and phase in ('SEEK','RUN','HOLD','COMPLETE','OPEN','FEED','RAISE'):
        angle=upper_motion_angle(phase,elapsed,rotation)
    elif phase in ("SEEK","RUN","HOLD","COMPLETE"):
        angle=motion_angle(phase,elapsed,rotation)
    elif phase in ("PAUSED","STOPPED","ERROR"):
        angle=getattr(canvas,"_machine_angle",math.radians(status.get("angle",0)))
    else:angle=0
    canvas._machine_angle=angle
    cx,cy,r=w*.5,73,26
    film_y=h-62
    length=film_y-cy-r-65
    pin_x,pin_y=cx+r*math.sin(angle),cy-r*math.cos(angle)
    bar_y=pin_y+math.sqrt(length*length-(pin_x-cx)**2)
    left,right=w*.22,w*.78
    text(18,20,"M1 FEED: "+("ON" if status["feed"] else "OFF"),green if status["feed"] else ink,"w")
    text(w*.67,20,"M2 CRANK: "+("ON" if status["crank"] else "OFF"),green if status["crank"] else ink,"w")
    canvas.create_oval(cx-r,cy-r,cx+r,cy+r,outline=quiet,width=2)
    canvas.create_line(cx,cy,pin_x,pin_y,fill=green if status["crank"] else ink,width=5)
    canvas.create_line(pin_x,pin_y,cx,bar_y,fill=orange,width=6)
    canvas.create_oval(cx-4,cy-4,cx+4,cy+4,fill=ink,outline="")
    canvas.create_oval(pin_x-5,pin_y-5,pin_x+5,pin_y+5,fill=orange,outline="")
    canvas.create_rectangle(cx-100,cy+r-4,cx-70,cy+r+10,fill=green if status["lower"] else quiet,outline="")
    canvas.create_line(cx-70,cy+r+3,cx-8,cy+r+3,fill=quiet,width=2)
    text(cx-110,cy+r+3,"LOWER CLICK" if status["lower"] else "LOWER released",green if status["lower"] else ink,"e",9)
    if status.get('upper_control'):
        canvas.create_rectangle(cx+70,cy-r-4,cx+100,cy-r+10,fill=green if status.get('upper') else quiet,outline='')
        text(cx+110,cy-r+3,'UPPER CLICK' if status.get('upper') else 'UPPER released',green if status.get('upper') else ink,'w',9)
    # Film material ticks advance with the logical feed timer, not motor time.
    completed=status.get("completed",0)
    base=max(0,completed-1) if phase=="COMPLETE" else completed
    if status.get('upper_control') and phase=='RAISE':base=max(0,completed-1)
    # Illustrative travel scales with commanded PWM, not calibrated film length.
    distance=(base*settings.feed+status.get("feed_elapsed",0))*.08*settings.feed_speed/50
    canvas.create_rectangle(20,film_y,w-20,film_y+15,fill="#437f94",outline="")
    for x in range(-50,int(w)+50,45):
        xx=x+distance%45
        if 20<xx<w-20:canvas.create_line(xx,film_y+1,xx,film_y+14,fill="#acdbe4")
    if phase in ("HOLD","COMPLETE"):
        canvas.create_rectangle(left-2,film_y,left+2,film_y+15,fill=orange,outline="")
        canvas.create_rectangle(right+2,film_y-1,right+10,film_y+17,fill="#102638",outline="")
        text(right+20,film_y+32,"CUT PIECE →",orange,"w",9)
    canvas.create_rectangle(left-7,bar_y,right+7,bar_y+9,fill="#93aabc",outline="")
    color=orange if phase in ("HOLD","COMPLETE") else "#b2c7d3"
    for x,label in ((left,"PASTING"),(right,"CUTTING")):
        canvas.create_line(x,bar_y+9,x,bar_y+17,fill=quiet,width=7)
        canvas.create_rectangle(x-8,bar_y+17,x+8,bar_y+65,fill=color,outline="")
        text(x+18,bar_y+40,label,anchor="w",size=9)
    roller_y=film_y-21
    canvas.create_oval(cx-21,roller_y-21,cx+21,roller_y+21,fill="#28485d",outline=green if status["feed"] else quiet,width=2)
    a=distance/21
    canvas.create_line(cx,roller_y,cx+17*math.cos(a),roller_y+17*math.sin(a),fill=ink,width=2)
    text(cx+30,roller_y,"MIDDLE FEED",anchor="w",size=9)
    canvas.create_text(20,h-36,text="POLYTHENE →   |   Illustrative pose/cuts only; bag geometry and real clearance unvalidated.",fill=quiet,anchor="nw",width=w-40,font=("Segoe UI",9))
