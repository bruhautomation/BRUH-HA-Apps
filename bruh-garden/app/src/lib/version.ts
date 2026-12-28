/** The add-on's version, as its config.yaml says it when the app was built
 *  (next.config.ts), so the footer cannot drift from the release running. */
export const APP_VERSION: string = process.env.NEXT_PUBLIC_APP_VERSION || 'dev';
