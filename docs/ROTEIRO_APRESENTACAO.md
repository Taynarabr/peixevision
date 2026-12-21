# Roteiro da apresentação — Semana Acadêmica (≈10 min)

## Antes (checklist do dia)
- [ ] Backend rodando: `uvicorn app.main:app --host 0.0.0.0 --port 8000`; abrir `http://localhost:8000/api/saude` → `modelo_carregado: true`
- [ ] Celular e notebook na **mesma rede** (o roteador do celular resolve se o Wi-Fi do evento bloquear). Plano B: backend no Colab + túnel
- [ ] App compilado (APK) instalado, com o modelo novo em `app/assets/modelo/`; aba **Modelo** mostrando "📱 No aparelho (offline)"
- [ ] (Plano B) modo **🖥️ Servidor** testado: aba **Modelo → Servidor → Salvar e testar** ✔
- [ ] Interface web aberta no projetor (aba "Sobre o modelo" já carregada)
- [ ] Pasta com fotos de teste **que não estavam no treino**: 1 tambaqui, 1 pirapitinga, 1 tucunaré, 1 peixe fora do escopo (ex.: pescada) e 1 foto ruim (escura)
- [ ] Se possível, um **peixe de verdade** (ou foto impressa) para fotografar ao vivo
- [ ] Apagar o histórico de testes ou deixar alguns exemplos bons

## Fala sugerida
1. **Problema (1 min).** "Em Parintins se vende tambaqui, pirapitinga, pacu… que são parecidos. Quem compra e até quem pesca nem sempre sabe qual é, nem se ele está em defeso."
2. **Solução (30 s).** "O PeixeVision identifica o peixe por foto, diz o quanto tem certeza e avisa as regras de pesca."
3. **Demonstração (4 min).**
   * Tambaqui: mostrar espécie, confiança, top-3, **mapa de atenção** e o **alerta de defeso** ("hoje o tambaqui está em defeso até 31/03").
   * Pirapitinga: mostrar que o top-3 traz o tambaqui como segunda opção e a dica de diferenciação.
   * **Peixe fora do escopo:** o sistema **não inventa**: responde "fora do escopo".
   * Foto escura/desfocada: aviso de qualidade.
   * Feedback "Não → espécie correta" e aba **Histórico** com a acurácia em campo.
   * Abra o **dossiê** de uma espécie: onde vive, mapa, regras de pesca e uma **receita**. Mostre o **calendário do defeso** e a busca por nome.
   * Uma foto de espécie muito parecida com outra: mostre a resposta **"gênero identificado"**.
   * **Modo avião ligado:** identifique de novo para mostrar que a IA roda dentro do celular (SDK nativo, sem internet).
4. **Como funciona (2 min).** Transferência de aprendizado (EfficientNet-B0 pré-treinada no ImageNet), base pública do iNaturalist (licenças CC) com as espécies descobertas automaticamente e filtradas pelo Amazon Fish, divisão por observação, calibração por temperatura, rejeição por confiança + similaridade, CAM.
5. **Resultados (1,5 min).** Aba "Sobre o modelo": acurácia, F1, matriz de confusão (quais espécies confunde), calibração (ECE antes/depois), AUROC fora do escopo, comparação de arquiteturas.
6. **Limitações e próximos passos (1 min).** espécies raras ficam de fora, viés das fotos (aquário × banca de feira), híbridos de piscicultura; próximos passos: mais fotos de feira, modelo quantizado (int8) mais leve no celular, detector YOLO para fotos com vários peixes.

## Perguntas prováveis
* **"A confiança de 96% é inventada?"** Não. É o softmax dos logits divididos pela temperatura T, aprendida na validação. O diagrama de confiabilidade mostra que, quando o modelo diz 90%, ele acerta perto de 90%.
* **"E se eu fotografar um peixe que não está no sistema?"** Ele precisa passar em dois testes: confiança ≥ limiar **e** similaridade com o padrão da espécie ≥ limiar. Medimos isso com fotos de 10 espécies que o modelo nunca viu (AUROC = …).
* **"Por que EfficientNet?"** Comparamos com MobileNetV3 e ResNet-50: melhor F1 na validação com só ~4 milhões de parâmetros e baixa latência em CPU.
* **"De onde vêm as imagens? Pode usar?"** iNaturalist, só fotos Creative Commons de observações confirmadas pela comunidade. Cada foto está creditada em `creditos.csv`. As espécies foram filtradas pela base científica Amazon Fish.
* **"Como evitaram resultado inflado?"** Divisão por observação (a mesma observação nunca aparece no treino e no teste), escolha do modelo pela validação, teste usado uma única vez.
* **"O que o mapa de calor mostra?"** É o CAM: a soma dos mapas da última convolução, ponderada pelos pesos da classe prevista. Mostra que regiões mais pesaram, por exemplo a nadadeira caudal com o ocelo do tucunaré.
