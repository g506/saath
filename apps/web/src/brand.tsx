import React from 'react';

export function Brand({homeLink=false}:{homeLink?:boolean}) {
 const content=<><img className="brand-logo" src="/brand/saath-mark.svg" alt="" width="40" height="40"/><span>saath</span><span className="brand-hindi" lang="hi">साथ</span></>;
 return homeLink?<a className="brand" href="/" aria-label="Saath home">{content}</a>:<div className="brand" aria-label="Saath">{content}</div>;
}
