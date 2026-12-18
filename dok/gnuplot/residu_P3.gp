# Masukan: dok/dat/residu_P3.dat
# Kolom: 1 idx_uji 2 true_eth 3 pred_eth 4 residu_eth 5 true_co 6 pred_co 7 residu_co
load "gnuplot/umum.gp"
set output "gbr/residu_P3.pdf"

set xlabel "Konsentrasi Etilena Acuan (ppm)"
set ylabel "Prediksi Etilena di Python (ppm)"
set xrange [0:22]
set yrange [0:22]

plot "dat/residu_P3.dat" using 2:3 with points pt 7 ps 0.45 lc rgb "#265C91" title "Prediksi Uji", \
     x ls 9 with lines title "Ideal y = x"
