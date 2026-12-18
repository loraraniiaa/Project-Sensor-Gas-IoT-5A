# Masukan: dok/dat/uji_acuan_papan.dat
# Kolom: 1 idx 2 rust_eth 3 py_eth 4 diff_eth 5 rust_co 6 py_co 7 diff_co
load "gnuplot/umum.gp"
set output "gbr/uji_acuan_papan.pdf"

set xlabel "Indeks vektor acuan (T-INF-01)"
set ylabel "|Keluaran ESP32-S3 - Python| (ppm)"
set xrange [0:101]
set yrange [0:0.06]
set style data linespoints

plot "dat/uji_acuan_papan.dat" using 1:4 ls 1 title "Selisih Etilena", \
     "" using 1:7 ls 2 title "Selisih CO", \
     0.05 ls 9 with lines title "Ambang T-INF-01 (0.05 ppm)"
