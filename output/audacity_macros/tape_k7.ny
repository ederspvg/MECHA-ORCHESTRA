;nyquist plug-in
;version 4
;type effect
;name "CB999 Tape K7"
;action "MECHA-ORCHESTRA CB999 (macro gerada; pipeline principal é headless)"
;control lowpass "Lowpass Hz" real "" 4200 800 12000
;control drive "Drive (clip)" real "" 0.7 0.1 1.5
;control flutter_mix "Flutter mix" real "" 0.08 0 0.5
(setf result (let ((sig (clip (lp (hp s 120) 4200) 0.7)))
  (sum sig (mult (delay sig 0.012 0.012) 0.08))))
