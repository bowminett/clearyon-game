// The page's title, icons and link preview live in index.html and public/, where a typo
// breaks nothing visible: links just quietly lose their picture.
import { describe, expect, it } from 'vitest'
import html from '../index.html?raw'
import manifest from '../public/manifest.json?raw'
import robots from '../public/robots.txt?raw'
import sitemap from '../public/sitemap.xml?raw'
import { SITE } from './share'

const home = `https://${SITE}/`
const published = Object.keys(import.meta.glob('../public/*')).map((p) => p.replace('../public', ''))

describe('index.html', () => {
  it('points at the real address, the same one the share text uses', () => {
    expect(html).toContain(`<link rel="canonical" href="${home}" />`)
    expect(html).toContain(`<meta property="og:url" content="${home}" />`)
    expect(sitemap).toContain(`<loc>${home}</loc>`)
    expect(robots).toContain(`Sitemap: ${home}sitemap.xml`)
  })

  it('only names icons and images that exist', () => {
    const links = [...html.matchAll(/<link rel="(?:icon|apple-touch-icon|manifest)".*?href="(.+?)"/g)]
    const image = html.match(/og:image" content="(.+?)"/)?.[1] ?? ''
    const { icons } = JSON.parse(manifest) as { icons: { src: string }[] }
    const files = [...links.map((m) => m[1]), image.replace(home, '/'), ...icons.map((i) => i.src)]
    expect(files).toHaveLength(7)
    for (const file of files) expect(published).toContain(file)
  })
})
