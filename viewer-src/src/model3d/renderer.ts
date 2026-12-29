/** Draws the surface of a model with WebGL2, lit from the eye. See `ui/model_view.py`. */

import type { Point } from "../geometry/matrix";
import type { Surface } from "../geometry/mesh";
import type { Orbit } from "../geometry/orbit";

const BACKGROUND = 48 / 255;
const MODEL_COLOR = [184 / 255, 194 / 255, 209 / 255] as const;
/** Bytes of a corner: its place and the normal of its triangle, three floats each. */
const STRIDE = 24;

const VERTEX = `#version 300 es
in vec3 place; in vec3 normal; uniform mat4 matrix; out vec3 towards;
void main() { gl_Position = matrix * vec4(place, 1.0); towards = normal; }`;
const FRAGMENT = `#version 300 es
precision highp float;
in vec3 towards; uniform vec3 forward; uniform vec3 color; out vec4 pixel;
void main() { pixel = vec4(color * (0.25 + 0.75 * abs(dot(towards, forward))), 1.0); }`;

export class ModelRenderer {
  private readonly gl: WebGL2RenderingContext;
  private readonly program: WebGLProgram;
  private readonly buffer: WebGLBuffer;
  private loaded: Surface | null = null;
  private corners = 0;

  /** Throws where WebGL2 does not start. */
  constructor(private readonly canvas: HTMLCanvasElement) {
    const gl = canvas.getContext("webgl2", { antialias: true });
    if (!gl) throw new Error("The 3D model cannot be drawn: WebGL2 does not start.");
    this.gl = gl;
    this.program = gl.createProgram();
    for (const [kind, source] of [
      [gl.VERTEX_SHADER, VERTEX],
      [gl.FRAGMENT_SHADER, FRAGMENT],
    ] as const) {
      const shader = gl.createShader(kind)!;
      gl.shaderSource(shader, source);
      gl.compileShader(shader);
      gl.attachShader(this.program, shader);
    }
    gl.linkProgram(this.program);
    if (!gl.getProgramParameter(this.program, gl.LINK_STATUS)) {
      throw new Error(`The 3D model cannot be drawn: ${gl.getProgramInfoLog(this.program)}`);
    }
    this.buffer = gl.createBuffer();
  }

  draw(surface: Surface, orbit: Orbit, size: Point) {
    const { gl, program, canvas } = this;
    const ratio = window.devicePixelRatio || 1;
    const [width, height] = size.map((value) => Math.max(Math.round(value * ratio), 1));
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    gl.viewport(0, 0, width, height);
    gl.clearColor(BACKGROUND, BACKGROUND, BACKGROUND, 1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.useProgram(program);
    if (this.loaded !== surface) this.load(surface);
    const uniform = (name: string) => gl.getUniformLocation(program, name);
    gl.uniformMatrix4fv(uniform("matrix"), true, orbit.matrix(size).flat());
    gl.uniform3f(uniform("forward"), ...orbit.forward);
    gl.uniform3f(uniform("color"), ...MODEL_COLOR);
    gl.enable(gl.DEPTH_TEST);
    gl.drawArrays(gl.TRIANGLES, 0, this.corners);
  }

  /** Frees what the graphics card holds; browsers allow only a few of these at once. */
  release() {
    this.gl.getExtension("WEBGL_lose_context")?.loseContext();
  }

  private load(surface: Surface) {
    const { gl, program } = this;
    const data = surface.buffer();
    this.corners = data.byteLength / STRIDE;
    gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.DYNAMIC_DRAW);
    for (const [name, offset] of [
      ["place", 0],
      ["normal", STRIDE / 2],
    ] as const) {
      const where = gl.getAttribLocation(program, name);
      gl.enableVertexAttribArray(where);
      gl.vertexAttribPointer(where, 3, gl.FLOAT, false, STRIDE, offset);
    }
    this.loaded = surface;
  }
}
