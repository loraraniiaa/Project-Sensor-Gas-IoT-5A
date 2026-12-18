# Masukan: dok/dat/baseline_drift_d3.dat
# Kolom: 1 waktu_s 2 s00_kohm 3 s02_kohm 4 s04_kohm 5 s06_kohm 6 s08_kohm
load "gnuplot/umum.gp"
set output "gbr/baseline_drift_d3.pdf"

set xlabel "Waktu perekaman (s)"
set ylabel "Resistansi garis dasar 0 ppm (kOhm)"
set yrange [0:*]

plot "dat/baseline_drift_d3.dat" using 1:2 ls 1 with lines title "s00 (TGS2602)", \
     "" using 1:3 ls 2 with lines title "s02 (TGS2600)", \
     "" using 1:4 ls 3 with lines title "s04 (TGS2610)", \
     "" using 1:5 ls 4 with lines title "s06 (TGS2620)"
