import {shots} from './examples'
const files = import.meta.glob('./tour/*.png', {eager:true,import:'default'})
export const image = i => files['./tour/'+shots[i][0]+'.png']
