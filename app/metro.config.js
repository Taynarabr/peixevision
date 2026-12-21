// Metro: trata .onnx como asset e enxerga o SDK local (../sdk/react-native).
const path = require('path');
const { getDefaultConfig } = require('expo/metro-config');

const config = getDefaultConfig(__dirname);
config.resolver.assetExts.push('onnx');
config.watchFolders = [...(config.watchFolders || []), path.resolve(__dirname, '../sdk/react-native')];
// o SDK usa as dependências instaladas no app (react-native, onnxruntime, jpeg-js…)
config.resolver.nodeModulesPaths = [path.resolve(__dirname, 'node_modules')];
module.exports = config;
