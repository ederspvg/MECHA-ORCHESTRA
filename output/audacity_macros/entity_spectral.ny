;nyquist plug-in
;version 4
;type effect
;name "CB999 Entity Spectral"
;action "MECHA-ORCHESTRA CB999 (macro gerada; pipeline principal é headless)"
;control delay_sec "Delay (s)" real "" 0.07 0.01 0.5
;control mix "Echo mix" real "" 0.5 0 0.95
;control lowpass "Lowpass Hz" real "" 2600 400 8000
(setf result (let ((dark (lp s 2600))
       (delayed (delay dark 0.07 0.07)))
  (clip (sum dark (mult delayed 0.5)) 0.85)))
