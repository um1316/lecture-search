player.js is Video.js 10 (@videojs/html 10.7.1, Apache-2.0) with the default video skin and the Hebrew
labels, bundled into one file so the app needs no internet. To rebuild it:

    npm install @videojs/html@10.7.1 esbuild@0.25
    # entry.js:
    #   import '@videojs/html/i18n';
    #   import '@videojs/html/i18n/locales/he/register';
    #   import '@videojs/html/video/player';
    #   import '@videojs/html/video/skin';
    #   export { chaptersTrack, getActiveTextCues } from '@videojs/html';
    npx esbuild entry.js --bundle --format=esm --minify --outfile=player.js
