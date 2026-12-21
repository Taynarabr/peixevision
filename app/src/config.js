// Endereço do backend PeixeVision.
//  • Computador e celular na mesma rede Wi-Fi: use o IP do computador, ex. "http://192.168.0.15:8000"
//    (no Windows: `ipconfig`; no Linux/Mac: `ip a` ou `ifconfig`).
//  • Backend rodando no Colab: cole a URL do túnel, ex. "https://xxxx.trycloudflare.com"
// O endereço também pode ser trocado dentro do app, na aba "Modelo" → Conexão.
export const API_PADRAO = 'http://192.168.0.15:8000';

// Onde a IA roda ao abrir o app:
//  'local'    -> no próprio celular, offline (SDK peixevision-react-native; precisa do app compilado)
//  'servidor' -> no backend FastAPI (funciona também no Expo Go)
// Se o modo local não estiver disponível, o app muda sozinho para 'servidor'.
export const MODO_PADRAO = 'local';
