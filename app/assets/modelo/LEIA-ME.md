# Modelo embarcado no app

`peixevision.onnx` e `modelo_mobile.json` ficam aqui. Os que vêm no repositório são **marcadores vazios**.
Depois do treino, troque-os por:
* o conteúdo de `modelo_app.zip` (Drive → PeixeVision/modelos/ultimo/), descompactado em `app/assets/`; ou
* `python treinamento/exportar_mobile.py` (copia de `backend/modelo/`).

Depois gere o app de novo (`npm run apk` ou `npx expo run:android`).
