import pandas as pd
import matplotlib.pyplot as plt
from sklearn.metrics import (ConfusionMatrixDisplay, confusion_matrix,
                             precision_recall_fscore_support)

# file snapshot -> kondisi asli (dilihat dari foto)
LABEL = {
    'AMAN_113158': 'AMAN', 'AMAN_113212': 'AMAN', 'AMAN_113222': 'AMAN',
    'AMAN_113232': 'AMAN', 'AMAN_113242': 'AMAN', 'AMAN_113253': 'PENYUSUP',
    'BERGESER_113210': 'BERGESER', 'BERGESER_113219': 'BERGESER',
    'BERGESER_113227': 'BERGESER', 'BERGESER_113237': 'BERGESER',
    'HILANG_113247': 'HILANG',
    'PENYUSUP_113206': 'PENYUSUP', 'PENYUSUP_113211': 'BERGESER',
    'PENYUSUP_113216': 'PENYUSUP', 'PENYUSUP_113223': 'PENYUSUP',
    'PENYUSUP_113235': 'PENYUSUP', 'PENYUSUP_113244': 'PENYUSUP',
    'PENYUSUP_113253': 'PENYUSUP',
}
KELAS = ['AMAN', 'BERGESER', 'HILANG', 'PENYUSUP']

df = pd.DataFrame({'file': list(LABEL), 'asli': list(LABEL.values())})
df['sistem'] = df['file'].str.split('_').str[0]   # status sistem = awalan nama file
df.to_csv('label_snapshot.csv', index=False)

p, r, f, n = precision_recall_fscore_support(df.asli, df.sistem, labels=KELAS)
tabel = pd.DataFrame({'Status': KELAS, 'Precision': p, 'Recall': r, 'F1-Score': f, 'Jumlah': n})
akurasi = (df.asli == df.sistem).mean() * 100
tabel.round(4).to_csv('tabel_metrik.csv', index=False)
print(tabel.round(4).to_string(index=False))
print(f"Akurasi: {akurasi:.2f}% dari {len(df)} snapshot")

cm = confusion_matrix(df.asli, df.sistem, labels=KELAS)
print(cm)
ConfusionMatrixDisplay(cm, display_labels=KELAS).plot(cmap='Blues', colorbar=False)
plt.title(f'Confusion Matrix (Akurasi {akurasi:.2f}%)')
plt.xlabel('Prediksi Sistem')
plt.ylabel('Kondisi Asli')
plt.tight_layout()
plt.savefig('confusion_matrix.png', dpi=300)