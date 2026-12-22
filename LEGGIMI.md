# Scanner DDT – programma per il PC (Windows)

Riceve i DDT scansionati con l'app del telefono attraverso Google Drive per desktop,
li archivia sul PC (cartelle anno/mese, verifica dell'impronta SHA-256), permette di
associare fornitore e trasportatore e crea ogni mese il file Excel `DDT_AAAA-MM.xlsx`.

- Drive viene liberato solo per i DDT **già inviati** dalla mail giornaliera
  e solo dopo aver verificato la copia sul PC.
- Il database `archivio_ddt.sqlite` sta nella cartella dell'archivio, pronto per methasync.
- La compilazione è automatica: GitHub crea `ScannerDDT-PC.exe` in *Releases → ultima*.
