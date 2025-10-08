import cv2
import numpy as np
import pandas as pd


VIDEO_FILE = '1000165416.mp4' 

# Faixa 1 (Matizes Baixos, próximos de 0 - vermelho)
lower_hsv_1 = np.array([0, 100, 100])
upper_hsv_1 = np.array([10, 255, 255])

# Faixa 2 (Matizes Altos, próximos de 179 - vermelho)
lower_hsv_2 = np.array([160, 100, 100])
upper_hsv_2 = np.array([179, 255, 255])

