import cv2
import numpy as np
import pandas as pd


VIDEO_FILE = r"video\20251008_01.mp4"

# Faixa 1 (Matizes Baixos, próximos de 0 - vermelho)
lower_hsv_1 = np.array([0, 100, 100])
upper_hsv_1 = np.array([10, 255, 255])

# Faixa 2 (Matizes Altos, próximos de 179 - vermelho)
lower_hsv_2 = np.array([160, 100, 100])
upper_hsv_2 = np.array([179, 255, 255])

def rastrear_objeto(frame, lower_hsv_1, upper_hsv_1, lower_hsv_2, upper_hsv_2):
    """
    Rastreia o objeto com base em faixas de cores HSV e retorna o centro (x, y) do objeto.
    """
    # 1. Converter para HSV
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    # 2. Criar as máscaras para as duas faixas de vermelho e uni-las
    mask1 = cv2.inRange(hsv, lower_hsv_1, upper_hsv_1)
    mask2 = cv2.inRange(hsv, lower_hsv_2, upper_hsv_2)
    final_mask = cv2.bitwise_or(mask1, mask2)
    
    # 3. Aplicar operações morfológicas para limpar a máscara (Filtragem de ruído)
    final_mask = cv2.erode(final_mask, None, iterations=2) # Diminui o ruído
    final_mask = cv2.dilate(final_mask, None, iterations=2) # Preenche buracos

    # 4. Encontrar contornos
    contours, _ = cv2.findContours(final_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    center = None
    
    if len(contours) > 0:
        # 5. Selecionar o maior contorno (deve ser a anilha/barra)
        c = max(contours, key=cv2.contourArea)
        
        # 6. Calcular o centro de massa do objeto rastreado (Moments)
        M = cv2.moments(c)
        if M["m00"] > 0:
            center_x = int(M["m10"] / M["m00"])
            center_y = int(M["m01"] / M["m00"])
            center = (center_x, center_y)

            # Opcional: Desenhar um círculo no centro rastreado para visualização
            cv2.circle(frame, center, 10, (0, 255, 0), -1) # Círculo verde
            
    return center, frame

cap = cv2.VideoCapture(VIDEO_FILE)

trajectory_data = [] 

frame_count = 0
fps = cap.get(cv2.CAP_PROP_FPS)

print(f"FPS do vídeo: {fps}")

while(cap.isOpened()):
    ret, frame = cap.read() # Lê o próximo quadro
    
    if ret:
       
        center, tracked_frame = rastrear_objeto(frame, lower_hsv_1, upper_hsv_1, lower_hsv_2, upper_hsv_2)
        
        if center:
            x, y = center
            trajectory_data.append([frame_count, x, y])
        
        cv2.imshow('1. EXTRAÇÃO - Rastreamento da Barra', tracked_frame)

        frame_count += 1
        
        # tempo de espera entre frames
        if cv2.waitKey(int(1000/fps)) & 0xFF == ord('q'):
            break
    else:
        break


cap.release()
cv2.destroyAllWindows()


df_trajectory = pd.DataFrame(trajectory_data, columns=['frame', 'x_pixel', 'y_pixel'])

print("-" * 50)
print("Fase 1: EXTRAÇÃO CONCLUÍDA")
print(f"Total de {len(df_trajectory)} pontos de dados extraídos.")
print("\nPrimeiras 5 Linhas de Dados Brutos (Pixels):")
print(df_trajectory.head())
print("-" * 50)
