// Renders the social preview image (og:image) from its SVG source; run after editing src/assets/og-image.svg and
// commit the PNG. Social sites do not show SVG previews, so the PNG is the published file.
import sharp from 'sharp';
import { fileURLToPath } from 'node:url';

const here = (p) => fileURLToPath(new URL(p, import.meta.url));
await sharp(here('../src/assets/og-image.svg')).png({ compressionLevel: 9 }).toFile(here('../public/og-image.png'));
console.log('wrote public/og-image.png');
