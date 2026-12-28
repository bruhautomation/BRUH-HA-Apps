// changelog.js is a copy of branding/ui/changelog.js, the one every BRUH panel carries.
export {};

declare global {
  var bruhChangelog: {
    open(options?: { url?: string; title?: string; close?: string; more?: string; failed?: string }): Promise<void>;
    newest(url: string): Promise<string>;
  };
}
