# Masukan: dok/dat/latensi.dat -- dua kolom: latensi_us proporsi_kumulatif
load "gnuplot/umum.gp"
set output "gbr/latensi_cdf.pdf"

set xlabel "Waktu inferensi di papan (us)"
set ylabel "Proporsi kumulatif"
set yrange [0:1]
set key bottom right

plot "dat/latensi_cdf.dat" using 1:2 ls 1 with lines title "CDF empiris (1000x)"
