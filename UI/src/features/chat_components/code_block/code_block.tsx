import React, { useState } from 'react';
import { Check, Copy } from 'lucide-react';
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter';
import { vscDarkPlus } from 'react-syntax-highlighter/dist/cjs/styles/prism';
import styles from './code_block.module.css';

interface CodeBlockProps {
  language: string;
  value: string;
}

/**
 * *
 *  * Code Block functionality.
 *  * @param {any} { language, value } - The { language, value } parameter.
 *  * @returns {any} The computed result.
 */
export const CodeBlock: React.FC<CodeBlockProps> = ({ language, value }) => {
  const [copied, setCopied] = useState(false);

  const handle_copy = async () => {
    await navigator.clipboard.writeText(value);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className={styles.container}>
      <div className={styles.header}>
        <span className={styles.language}>{language || 'code'}</span>
        <button
          onClick={handle_copy}
          className={styles.copyButton}
          aria-label="Copy code"
        >
          {copied ? (
            <span className={styles.copiedText}>
              <Check className={styles.icon} />
              <span>Copied!</span>
            </span>
          ) : (
            <>
              <Copy className={styles.icon} />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>

      <SyntaxHighlighter
        language={language}
        style={vscDarkPlus}
        customStyle={{ margin: 0, borderRadius: 0 }}
        wrapLongLines={true}
      >
        {value}
      </SyntaxHighlighter>
    </div>
  );
};