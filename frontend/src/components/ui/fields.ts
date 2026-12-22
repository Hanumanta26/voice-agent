/** Class names for native form controls, matching the Input component. */
export const controlBase =
  "w-full min-w-0 rounded-lg border border-input bg-card text-sm transition-colors outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/20 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-input/30";

export const textareaClass = `${controlBase} px-3 py-2 leading-relaxed`;

export const selectClass = `${controlBase} h-10 px-3`;

export const codeAreaClass = `${controlBase} px-3 py-2 font-mono text-xs leading-relaxed`;
