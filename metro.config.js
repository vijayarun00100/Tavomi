const {getDefaultConfig, mergeConfig} = require('@react-native/metro-config');
const path = require('node:path');

const defaults = getDefaultConfig(__dirname);
const excluded = ['private', 'server', 'docs', 'ios/Pods', 'ios/build', 'android/build', 'android/app/build', 'dist'].map(name =>
  new RegExp('^' + path.resolve(__dirname, name).replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '[/\\\\]'),
);
module.exports = mergeConfig(defaults, {
  resolver: {blockList: [defaults.resolver.blockList, ...excluded]},
});
