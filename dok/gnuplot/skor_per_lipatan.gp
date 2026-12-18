# Masukan: dok/dat/skor_per_lipatan.dat
# Kolom: 1 lipatan 2 mae_eth 3 dasar_mae_eth 4 mae_co 5 dasar_mae_co 6 r2_eth 7 r2_co
load "gnuplot/umum.gp"
set output "gbr/skor_per_lipatan.pdf"

set xlabel "Lipatan validasi silang (blok waktu + jeda)"
set ylabel "MAE Etilena (ppm)"
set xtics 1
set yrange [0:*]
set style data linespoints

plot "dat/skor_per_lipatan.dat" using 1:2 ls 1 title "Model Utama (64 fitur)", \
     "" using 1:3 ls 9 title "Garis Dasar (16 fitur mean)"
