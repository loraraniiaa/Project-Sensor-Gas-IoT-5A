# Masukan: dok/dat/residu_P3.dat
# Kolom: 1 idx_uji 2 true_eth 3 pred_eth 4 residu_eth 5 true_co 6 pred_co 7 residu_co
load "gnuplot/umum.gp"
set output "gbr/sebaran_residu_co_P3.pdf"

set xlabel "Konsentrasi CO Acuan (ppm)"
set ylabel "Residu CO Prediksi - Acuan (ppm)"
set xrange [0:550]
set yrange [-250:250]

plot "dat/residu_P3.dat" using 5:7 with points pt 7 ps 0.45 lc rgb "#185636" title "Residu CO (ppm)", \
     0 ls 9 with lines title "Garis nol (y = 0)"
