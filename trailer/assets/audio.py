C=9.5
F=1.2
TY=33.7; AG=37.3; IN=39.85; EN=43.85
ev=[]
def a(name,t,vol=1.0): ev.append((name,round(t,3),vol))
def c(name,t,vol=1.0): a(name,C+t*F,vol)
for t in [0,0.8,1.6,2.4,2.8,3.2,3.6,4.4,6.0]: a('click',t,0.7)
a('error',5.25,0.9); a('boom',7.0,0.6)
for i in range(12): a('pop',6.0+i*0.05,0.35)
a('whoosh',7.85,0.8); a('pop',8.15,0.8)
# chat (local + C)
c('click',0.9); c('whoosh',1.0,0.9)
import sys
sys.path.insert(0,'/tmp/gen')
for s0,s1 in [(1.9,3.0),(7.0,8.6)]:
    n=int((s1-s0-0.15)*F/0.09)
    for j in range(n): a('key',C+s0*F+j*0.09,0.8)
for t in [3.0,8.6,10.25]: c('send',t)
for t in [5.0,13.45]: c('send',t,0.8)
for t in [3.9,6.05,9.3,12.6,14.7]: c('recv',t,0.8)
for t in [4.35,9.6,11.0,12.9]: c('pop',t,0.6)
for t in [3.7,5.9,9.15,10.85,14.55]: c('tick',t)
c('success',15.2,0.8)
c('whoosh',16.6,0.7)
c('boom',18.5,0.7)
a('whoosh',TY,0.7)
for i in range(12): a('pop',TY+0.2+i*0.1,0.45)
for i in range(4): a('tick',TY+1.85+i*0.12,0.8)
for i in range(5): a('pop',AG+i*0.3,0.9)
a('whoosh',AG+1.45,0.7)
for j in range(12): a('key',IN+0.1+j*0.09,0.8)
a('click',IN+1.4); a('success',IN+1.5,0.7)
a('boom',EN+0.1,0.9)
out=[]
lane={}
# assign lanes greedily for overlap
import subprocess, json
dur={}
for n in set(e[0] for e in ev):
    dur[n]=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',f'/tmp/work/trailer/assets/sfx/{n}.wav']).strip())
lanes=[]
for i,(n,t,v) in enumerate(sorted(ev,key=lambda e:e[1])):
    end=t+dur[n]
    for li,le in enumerate(lanes):
        if le<=t: lanes[li]=end; L=li; break
    else:
        lanes.append(end); L=len(lanes)-1
    out.append(f'<audio id="sfx{i}" class="clip" src="assets/sfx/{n}.wav" data-start="{t}" data-duration="{round(dur[n],3)}" data-track-index="{10+L}" data-volume="{v}"></audio>')
music=[
 '<audio id="mus-a" class="clip" src="assets/audio/egmont.ogg" data-start="0" data-media-start="0" data-duration="8.5" data-track-index="7" data-volume="0.85" data-fade-out="0.7"></audio>',
 '<audio id="mus-b" class="clip" src="assets/audio/egmont.ogg" data-start="9.3" data-media-start="143.8" data-duration="24.6" data-track-index="8" data-volume="0.85" data-fade-in="0.2" data-fade-out="0.35"></audio>',
 '<audio id="mus-c" class="clip" src="assets/audio/egmont.ogg" data-start="33.7" data-media-start="444" data-duration="16.15" data-track-index="7" data-volume="0.85" data-fade-in="0.15" data-fade-out="2"></audio>',
]
html="\n      ".join(music+out)
s=open('/tmp/work/trailer/index.html').read()
import re
s=re.sub(r'\n      <audio.*?</audio>','',s,flags=re.S)
s=s.replace('\n    </div>\n    <script>','\n      '+html+'\n    </div>\n    <script>',1)
open('/tmp/work/trailer/index.html','w').write(s)
print(len(out),'sfx, lanes',len(lanes))
