;nyquist plug-in
;version 4
;type effect
;name "CB999 Radio Lo-Fi"
;action "MECHA-ORCHESTRA CB999 (macro gerada; pipeline principal é headless)"
;control highpass "Highpass Hz" real "" 350 80 2000
;control lowpass "Lowpass Hz" real "" 3400 800 12000
;control drive "Drive (clip)" real "" 0.85 0.1 1.5
(setf result (mult 0.9 (clip (lp (hp s 350) 3400) 0.85)))
