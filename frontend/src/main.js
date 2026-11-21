import { mount } from 'svelte'
import './app.css'
import App from './App.svelte'
import { installApiFetch } from './lib/api.js'
import { quietConsole } from './lib/quietConsole.js'

quietConsole()
installApiFetch()

const app = mount(App, {
  target: document.getElementById('app'),
})

export default app
