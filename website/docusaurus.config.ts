import {themes as prismThemes} from 'prism-react-renderer';
import type {Config} from '@docusaurus/types';
import type * as Preset from '@docusaurus/preset-classic';

const config: Config = {
  title: 'ChirpStack for Home Assistant',
  tagline: 'Full-featured ChirpStack v4 LoRaWAN integration for Home Assistant',
  favicon: 'img/favicon.ico',

  url: 'https://narioinc.github.io',
  baseUrl: '/ha-chirpstack/',

  organizationName: 'narioinc',
  projectName: 'ha-chirpstack',
  trailingSlash: false,

  onBrokenLinks: 'throw',
  markdown: {
    hooks: {
      onBrokenMarkdownLinks: 'warn',
    },
  },

  i18n: {
    defaultLocale: 'en',
    locales: ['en'],
  },

  presets: [
    [
      'classic',
      {
        docs: {
          routeBasePath: '/',
          sidebarPath: './sidebars.ts',
          editUrl: 'https://github.com/narioinc/ha-chirpstack/tree/main/website/',
        },
        blog: false,
        theme: {
          customCss: './src/css/custom.css',
        },
      } satisfies Preset.Options,
    ],
  ],

  themeConfig: {
    navbar: {
      title: 'ChirpStack for Home Assistant',
      items: [
        {
          type: 'docSidebar',
          sidebarId: 'docsSidebar',
          position: 'left',
          label: 'Documentation',
        },
        {
          href: 'https://github.com/narioinc/ha-chirpstack',
          label: 'GitHub',
          position: 'right',
        },
      ],
    },
    footer: {
      style: 'dark',
      links: [
        {
          title: 'Documentation',
          items: [
            {label: 'Introduction', to: '/'},
            {label: 'Installation', to: '/installation'},
            {label: 'Entities & Devices', to: '/entities-and-devices'},
          ],
        },
        {
          title: 'Configuration',
          items: [
            {label: 'Global API Key Setup', to: '/configuration/global-api-key'},
            {label: 'Tenant API Key Setup', to: '/configuration/tenant-api-key'},
            {label: 'Multi-Hub & Options', to: '/configuration/multi-hub'},
          ],
        },
        {
          title: 'Project',
          items: [
            {
              label: 'GitHub Repository',
              href: 'https://github.com/narioinc/ha-chirpstack',
            },
            {
              label: 'Issue Tracker',
              href: 'https://github.com/narioinc/ha-chirpstack/issues',
            },
          ],
        },
      ],
      copyright: `Copyright © ${new Date().getFullYear()} narioinc. Built with Docusaurus.`,
    },
    prism: {
      theme: prismThemes.github,
      darkTheme: prismThemes.dracula,
      additionalLanguages: ['bash', 'json', 'yaml', 'python'],
    },
  } satisfies Preset.ThemeConfig,
};

export default config;
