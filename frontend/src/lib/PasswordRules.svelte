<script>
  // Lista wymagań silnego hasła (passwordRules z password.js) z bieżącym stanem spełnienia.
  let { id, rules } = $props();
</script>

<ul class="password-rules" {id}>
  {#each rules as rule (rule.key)}
    <li class:ok={rule.ok}>
      <i class="{rule.ok ? 'fa-solid fa-circle-check' : 'fa-regular fa-circle'}" aria-hidden="true"></i>
      {rule.label}<span class="sr-only">{rule.ok ? " - spełnione" : " - niespełnione"}</span>
    </li>
  {/each}
</ul>

<style>
  .password-rules {
    list-style: none;
    margin: 10px 0 0;
    padding: 0;
    display: grid;
    gap: 5px;
    font-size: 13px;
    color: var(--text-500);
  }

  .password-rules i {
    width: 16px;
    margin-right: 4px;
  }

  .password-rules li.ok {
    color: var(--text-800);
  }

  .password-rules li.ok i {
    color: var(--pink);
  }

  .sr-only {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }
</style>
