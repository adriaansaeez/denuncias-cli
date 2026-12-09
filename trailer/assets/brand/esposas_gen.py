import math,sys
W,H=54,26
g=[[None]*W for _ in range(H)]
def put(x,y,c):
    if 0<=x<W and 0<=y<H: g[y][x]=c
def ring(cx,cy,R,r):
    for y in range(H):
        for x in range(W):
            d=math.hypot(x+.5-cx,y+.5-cy)
            if r<=d<=R:
                a=math.atan2(y+.5-cy,x+.5-cx)
                # light from top-left
                l=math.cos(a+2.36)
                c='M' if abs(l)<.45 else ('L' if l>0 else 'D')
                if d>R-1.1 and l>.3: c='H'
                put(x,y,c)
# left & right cuffs
ring(10,13,9,5.6); ring(44,13,9,5.6)
# lock blocks
def box(x0,y0,x1,y1):
    for y in range(y0,y1+1):
        for x in range(x0,x1+1):
            c='M'
            if y==y0: c='L'
            if y==y1 or x==x1: c='D'
            put(x,y,c)
    put(x0+2,(y0+y1)//2,'K'); put(x0+2,(y0+y1)//2+1,'K')  # keyhole
box(16,8,20,17); box(33,8,37,17)
# chain links (alternating)
def hlink(x0,y):
    for x in range(x0+1,x0+5): put(x,y-2,'L'); put(x,y+2,'D')
    for yy in (y-1,y,y+1): put(x0,yy,'M'); put(x0+5,yy,'D')
    put(x0+1,y-1,'H')
def vlink(x,y):
    for yy in range(y-3,y+4): put(x,yy,'M'); put(x+1,yy,'D')
    put(x,y-3,'L')
hlink(21,12); vlink(26,12); hlink(27,12)
# outline
O=[[g[y][x] for x in range(W)] for y in range(H)]
for y in range(H):
    for x in range(W):
        if g[y][x] is None:
            for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
                xx,yy=x+dx,y+dy
                if 0<=xx<W and 0<=yy<H and g[yy][xx] not in (None,'O'):
                    O[y][x]='O';break
pal={'H':'#ffffff','L':'#e4e9f1','M':'#b3bdcc','D':'#6c7a90','K':'#02001f','O':'#02001f'}
for a in sys.argv[1:]:
    if a.startswith('accent'): pal['H']='#ffd400'
P=int(dict(a.split('=') for a in sys.argv[1:] if '=' in a).get('px',8))
rects=''.join(f'<rect x="{x*P}" y="{y*P}" width="{P}" height="{P}" fill="{pal[O[y][x]]}"/>' for y in range(H) for x in range(W) if O[y][x])
print(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W*P} {H*P}" width="{W*P}" height="{H*P}" shape-rendering="crispEdges">{rects}</svg>')
