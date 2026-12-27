'use strict';
// No network, clock or live journal. Each line is a single as-of date.
// Scores and settlement dividends never enter this process.
const {evaluate,grade}=require('./decision.cjs');
const rl=require('node:readline').createInterface({input:process.stdin,crlfDelay:Infinity});
rl.on('line',line=>{
  const {cases,groups,ratings,now}=JSON.parse(line);
  const answers=[];
  for(const group of groups){
    const v={...ratings,dynamicGates:group.gates,validatedScales:{FTB:group.scale,BKT:group.scale}};
    const results=[];
    for(const i of group.indices){
      const {quote,game,listing,history,pools}=cases[i];
      const a=evaluate(quote,[game],[listing],v,now,history,{study:group.study,pools});
      if(a.pick&&grade(a.rule,...a.score)!==true)throw Error('projection mismatch');
      delete a.inputs;delete a.stamp;delete a.marketProbabilities;
      results.push(a);
    }
    answers.push(results);
  }
  process.stdout.write(JSON.stringify(answers)+'\n');
});
