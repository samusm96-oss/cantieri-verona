#!/bin/bash
# Disegna il plastico in 4x3 tasselli con 24 px di sovrapposizione, poi li unisce.
W=8000; H=4970; C=4; R=3; OV=24; S=14
mkdir -p tasselli
for r in $(seq 0 $((R-1))); do for c in $(seq 0 $((C-1))); do
  f=tasselli/t_${r}_${c}.png; [ -f "$f" ] && continue
  read x0 x1 y0 y1 < <(python3 -c "
W,H,C,R,OV=$W,$H,$C,$R,$OV;c,r=$c,$r
x0=max(0,c*W//C-OV);x1=min(W,(c+1)*W//C+OV);y0=max(0,r*H//R-OV);y1=min(H,(r+1)*H//R+OV)
print(x0,x1,y0,y1)")
  # Blender: bordo in frazioni, y dal basso
  python3 render.py scena.geojson $f $W $S $(python3 -c "print($x0/$W, 1-$y1/$H, $x1/$W, 1-$y0/$H)") > tasselli/log_${r}_${c}.txt 2>&1
  echo "$r $c $x0 $x1 $y0 $y1 $(date +%T)" >> tasselli/fatti.txt
done; done
echo FINITO >> tasselli/fatti.txt
