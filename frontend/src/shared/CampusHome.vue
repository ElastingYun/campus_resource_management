<template>
  <main class="campus-home">
    <header>
      <p>校园资源服务平台</p>
      <h1>选择使用身份</h1>
    </header>
    <div class="entries">
      <a href="#student">
        <h2>学生预约</h2>
        <p>查询空闲座位、预约自习、现场签到。</p>
        <span>进入学生端 <span aria-hidden="true">→</span></span>
      </a>
      <a href="#admin">
        <h2>管理员工作台</h2>
        <p>管理教室上架与停用，处理维修工单。</p>
        <span>进入管理端 <span aria-hidden="true">→</span></span>
      </a>
    </div>
  </main>
</template>

<style scoped>
.campus-home { max-width: 58rem; margin: auto; padding: clamp(2.5rem, 10vw, 7rem) 1.25rem 3rem; }
header p { color: #3c6450; font-weight: 600; margin: 0 0 .4rem; }
h1 { font-size: clamp(2rem, 6vw, 3.4rem); margin: 0 0 1.8rem; }
.entries { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; }
.entries a {
  color: #162e25;
  background: #e9f3ec;
  border: 1px solid #bcd1c2;
  border-radius: 1rem;
  padding: 1.5rem;
  text-decoration: none;
}
.entries a:hover { border-color: #35604b; background: #deeee2; }
.entries a:last-child { background: #fff9ed; border-color: #d9ccb4; }
.entries a:last-child:hover { background: #f8edda; border-color: #967e55; }
.entries a:focus-visible { outline: 2px solid #2c543e; outline-offset: 3px; }
.entries a > span { display: block; margin-top: 1.35rem; font-weight: 650; }
.entries h2 { margin: 0 0 .5rem; }
.entries p { margin: 0; line-height: 1.55; }
@media (max-width: 600px) { .entries { grid-template-columns: 1fr; } }
</style>
