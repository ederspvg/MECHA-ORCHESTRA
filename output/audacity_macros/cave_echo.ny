;nyquist plug-in
;version 4
;type effect
;name "CB999 Cave Echo"
;action "MECHA-ORCHESTRA CB999 (macro gerada; pipeline principal é headless)"
;control delay_sec "Delay (s)" real "" 0.18 0.03 1
;control mix "Echo mix" real "" 0.35 0 0.9
;control lowpass "Lowpass Hz" real "" 3200 500 12000
(setf result (let ((delayed (delay (lp s 3200) 0.18 0.18)))
  (sum s (mult delayed 0.35))))
