import type {SidebarsConfig} from '@docusaurus/plugin-content-docs';

const sidebars: SidebarsConfig = {
  docsSidebar: [
    'intro',
    'installation',
    {
      type: 'category',
      label: 'Configuration',
      collapsed: false,
      items: [
        'configuration/global-api-key',
        'configuration/tenant-api-key',
        'configuration/multi-hub',
      ],
    },
    'entities-and-devices',
    'realtime-and-downlinks',
    'blueprints',
    'troubleshooting',
    'roadmap',
  ],
};

export default sidebars;
