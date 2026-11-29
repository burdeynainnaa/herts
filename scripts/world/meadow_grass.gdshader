shader_type spatial;
render_mode cull_disabled, diffuse_burley, specular_disabled;

varying vec3 meadow_position;

void vertex() {
	meadow_position = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	float sway = sin(TIME * 1.15 + meadow_position.x * 0.18 + meadow_position.z * 0.12);
	float height_weight = smoothstep(0.03, 0.8, VERTEX.y);
	VERTEX.x += sway * height_weight * 0.025;
	VERTEX.z += sway * height_weight * 0.012;
}

void fragment() {
	float patch = sin(meadow_position.x * 0.11 + sin(meadow_position.z * 0.08) * 1.7);
	patch += sin(meadow_position.z * 0.14 - meadow_position.x * 0.045);
	patch += sin(meadow_position.x * 0.045 + meadow_position.z * 0.06 + 1.1);
	float deep_green = smoothstep(-0.4, 1.4, patch);
	ALBEDO = COLOR.rgb * mix(vec3(1.0), vec3(0.58, 0.76, 0.55), deep_green * 0.75);
	ROUGHNESS = 1.0;
}
