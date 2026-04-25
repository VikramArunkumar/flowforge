# ============================================================
# FlowForge — AI-Powered 3D Asset Optimizer for Blender
# Version: 1.0.0  |  Author: FlowForge MVP
# Install: Blender → Edit → Preferences → Add-ons → Install
# ============================================================

bl_info = {
    "name":        "FlowForge",
    "author":      "FlowForge",
    "version":     (1, 0, 0),
    "blender":     (3, 0, 0),
    "location":    "View3D › Sidebar › FlowForge",
    "description": "AI-powered 3D asset optimizer — analyzes your mesh and suggests one-click fixes.",
    "category":    "Mesh",
}

import bpy


# ──────────────────────────────────────────────────────────
# GLOBAL STATE
# Stored on the scene so it survives operator calls.
# ──────────────────────────────────────────────────────────

def _state(context):
    """Return (or create) the FlowForge state dict stored on the scene."""
    scene = context.scene
    if not hasattr(scene, "_flowforge"):
        scene._flowforge = {
            "status":        "ready",       # ready | analyzing | done | error
            "message":       "Select an object and click Analyze.",
            "suggestions":   [],            # list of {"label", "action"}
            "before_polys":  None,
            "after_polys":   None,
            "object_name":   "",
            "object_type":   "",
        }
    return scene._flowforge


# ──────────────────────────────────────────────────────────
# SUGGESTION ENGINE  (rule-based — no external API needed)
# ──────────────────────────────────────────────────────────

def generate_suggestions(meta: dict) -> list:
    """
    Pure function: given object metadata return a list of
    {"label": str, "action": str} dicts.
    """
    suggestions = []
    poly_count  = meta.get("poly_count", 0)
    obj_type    = meta.get("type", "")

    if obj_type != "MESH":
        # Non-mesh objects get limited options
        suggestions.append({"label": "Convert to Mesh",      "action": "CONVERT_MESH"})
        return suggestions

    # ---- poly-count rules ----
    if poly_count > 500_000:
        suggestions.append({"label": "⚡ Decimate (Aggressive — 10%)", "action": "DECIMATE_AGGRESSIVE"})
        suggestions.append({"label": "Decimate (Light — 50%)",          "action": "DECIMATE_LIGHT"})
        suggestions.append({"label": "Apply Smooth Shading",            "action": "SMOOTH"})

    elif poly_count > 50_000:
        suggestions.append({"label": "Decimate Mesh (50%)",             "action": "DECIMATE_LIGHT"})
        suggestions.append({"label": "Apply Smooth Shading",            "action": "SMOOTH"})

    elif poly_count < 1_000:
        suggestions.append({"label": "Add Subdivision Surface",         "action": "SUBDIVIDE"})
        suggestions.append({"label": "Add Multires Modifier",           "action": "MULTIRES"})

    else:
        # mid-range mesh — sensible defaults
        suggestions.append({"label": "Apply Smooth Shading",            "action": "SMOOTH"})
        suggestions.append({"label": "Apply Flat Shading",              "action": "FLAT"})

    # ---- always available ----
    suggestions.append({"label": "Smart UV Unwrap",                      "action": "UV_UNWRAP"})
    suggestions.append({"label": "Recalculate Normals (Outward)",        "action": "NORMALS"})
    suggestions.append({"label": "Remove Doubles / Merge by Distance",   "action": "MERGE_DOUBLES"})

    return suggestions


# ──────────────────────────────────────────────────────────
# ACTION SYSTEM
# ──────────────────────────────────────────────────────────

def apply_action(action: str, context) -> tuple[bool, str]:
    """
    Apply the given action to the active object.
    Returns (success: bool, message: str).
    """
    obj = context.active_object
    if obj is None:
        return False, "No active object."

    try:
        if action == "DECIMATE_AGGRESSIVE":
            mod = obj.modifiers.new(name="FF_Decimate", type='DECIMATE')
            mod.ratio = 0.10
            return True, f"Decimate modifier added (ratio 0.10)."

        elif action == "DECIMATE_LIGHT":
            mod = obj.modifiers.new(name="FF_Decimate", type='DECIMATE')
            mod.ratio = 0.50
            return True, "Decimate modifier added (ratio 0.50)."

        elif action == "SMOOTH":
            bpy.ops.object.shade_smooth()
            return True, "Smooth shading applied."

        elif action == "FLAT":
            bpy.ops.object.shade_flat()
            return True, "Flat shading applied."

        elif action == "UV_UNWRAP":
            if obj.type != 'MESH':
                return False, "UV Unwrap requires a mesh object."
            # Must be in Edit Mode for UV ops
            prev_mode = obj.mode
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.uv.smart_project(angle_limit=66.0, island_margin=0.02)
            bpy.ops.object.mode_set(mode=prev_mode)
            return True, "Smart UV Unwrap completed."

        elif action == "SUBDIVIDE":
            mod = obj.modifiers.new(name="FF_Subsurf", type='SUBSURF')
            mod.levels = 2
            mod.render_levels = 2
            return True, "Subdivision Surface modifier added (level 2)."

        elif action == "MULTIRES":
            mod = obj.modifiers.new(name="FF_Multires", type='MULTIRES')
            return True, "Multires modifier added."

        elif action == "NORMALS":
            prev_mode = obj.mode
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.mesh.normals_make_consistent(inside=False)
            bpy.ops.object.mode_set(mode=prev_mode)
            return True, "Normals recalculated outward."

        elif action == "MERGE_DOUBLES":
            prev_mode = obj.mode
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.mesh.remove_doubles(threshold=0.0001)
            bpy.ops.object.mode_set(mode=prev_mode)
            return True, "Merged vertices by distance."

        elif action == "CONVERT_MESH":
            bpy.ops.object.convert(target='MESH')
            return True, "Object converted to mesh."

        else:
            return False, f"Unknown action: {action}"

    except Exception as e:
        return False, f"Error: {e}"


# ──────────────────────────────────────────────────────────
# OPERATORS
# ──────────────────────────────────────────────────────────

class FLOWFORGE_OT_analyze(bpy.types.Operator):
    """Analyze the selected object and generate optimization suggestions."""
    bl_idname  = "flowforge.analyze"
    bl_label   = "Analyze Scene"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        state = _state(context)
        obj   = context.active_object

        # ── guard: nothing selected ──
        if obj is None:
            state["status"]  = "error"
            state["message"] = "⚠ No object selected. Click an object first."
            state["suggestions"] = []
            return {'FINISHED'}

        # ── extract metadata ──
        meta = {
            "name":       obj.name,
            "type":       obj.type,
            "poly_count": 0,
        }

        if obj.type == 'MESH' and obj.data:
            meta["poly_count"] = len(obj.data.polygons)

        # ── run suggestion engine ──
        suggestions = generate_suggestions(meta)

        # ── store results in state ──
        state["status"]       = "done"
        state["object_name"]  = meta["name"]
        state["object_type"]  = meta["type"]
        state["before_polys"] = meta["poly_count"]
        state["after_polys"]  = None
        state["suggestions"]  = suggestions
        state["message"]      = (
            f"'{meta['name']}' · {meta['type']} · "
            f"{meta['poly_count']:,} polygons"
        )

        self.report({'INFO'}, f"FlowForge: {len(suggestions)} suggestions ready.")
        return {'FINISHED'}


class FLOWFORGE_OT_apply_action(bpy.types.Operator):
    """Apply a FlowForge optimization action."""
    bl_idname  = "flowforge.apply_action"
    bl_label   = "Apply FlowForge Action"
    bl_options = {'REGISTER', 'UNDO'}

    action: bpy.props.StringProperty(name="Action", default="")  # type: ignore

    def execute(self, context):
        state = _state(context)

        success, msg = apply_action(self.action, context)

        if success:
            self.report({'INFO'}, f"FlowForge ✓ — {msg}")
            state["message"] = f"✓ {msg}"

            # Update after-poly count if still on a mesh
            obj = context.active_object
            if obj and obj.type == 'MESH' and obj.data:
                # Apply modifiers in eval state for an accurate count
                depsgraph  = context.evaluated_depsgraph_get()
                obj_eval   = obj.evaluated_get(depsgraph)
                after_count = len(obj_eval.data.polygons)
                state["after_polys"] = after_count
        else:
            self.report({'WARNING'}, f"FlowForge — {msg}")
            state["message"] = f"⚠ {msg}"

        return {'FINISHED'}


class FLOWFORGE_OT_reset(bpy.types.Operator):
    """Reset FlowForge panel state."""
    bl_idname = "flowforge.reset"
    bl_label  = "Reset"

    def execute(self, context):
        scene = context.scene
        if hasattr(scene, "_flowforge"):
            del scene._flowforge
        return {'FINISHED'}


# ──────────────────────────────────────────────────────────
# UI PANEL
# ──────────────────────────────────────────────────────────

class FLOWFORGE_PT_main(bpy.types.Panel):
    """FlowForge sidebar panel."""
    bl_label       = "FlowForge"
    bl_idname      = "FLOWFORGE_PT_main"
    bl_space_type  = "VIEW_3D"
    bl_region_type = "UI"
    bl_category    = "FlowForge"          # Tab name in the N-panel

    def draw(self, context):
        layout = self.layout
        state  = _state(context)
        obj    = context.active_object

        # ── Header / branding ──
        header = layout.box()
        header.label(text="⚙ FlowForge Optimizer", icon='MODIFIER')

        # ── Selected object info ──
        info_box = layout.box()
        if obj:
            info_box.label(text=f"Object: {obj.name}", icon='OBJECT_DATA')
            info_box.label(text=f"Type:   {obj.type}")
            if obj.type == 'MESH' and obj.data:
                info_box.label(text=f"Polys:  {len(obj.data.polygons):,}")
        else:
            info_box.label(text="No object selected.", icon='ERROR')

        layout.separator()

        # ── Analyze button ──
        row = layout.row()
        row.scale_y = 1.6
        row.operator("flowforge.analyze", text="🔍 Analyze Scene", icon='VIEWZOOM')

        layout.separator()

        # ── Status message ──
        status_box = layout.box()
        status_icon = 'INFO' if state["status"] != "error" else 'ERROR'
        status_box.label(text=state["message"], icon=status_icon)

        # ── Before / After poly count ──
        if state["before_polys"] is not None:
            ba_box = layout.box()
            ba_box.label(text="Poly Count", icon='MESH_DATA')
            row = ba_box.row()
            row.label(text=f"Before: {state['before_polys']:,}")
            if state["after_polys"] is not None:
                diff = state["after_polys"] - state["before_polys"]
                sign = "+" if diff >= 0 else ""
                row.label(text=f"After:  {state['after_polys']:,}  ({sign}{diff:,})")

        # ── Suggestions ──
        suggestions = state.get("suggestions", [])
        if suggestions:
            layout.separator()
            sug_box = layout.box()
            sug_box.label(text="Suggestions:", icon='LIGHT')

            for s in suggestions:
                op = sug_box.operator(
                    "flowforge.apply_action",
                    text=s["label"],
                    icon='PLAY',
                )
                op.action = s["action"]

        # ── Reset ──
        layout.separator()
        layout.operator("flowforge.reset", text="Reset", icon='X')


# ──────────────────────────────────────────────────────────
# REGISTRATION
# ──────────────────────────────────────────────────────────

_classes = [
    FLOWFORGE_OT_analyze,
    FLOWFORGE_OT_apply_action,
    FLOWFORGE_OT_reset,
    FLOWFORGE_PT_main,
]


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)
    print("FlowForge: registered successfully.")


def unregister():
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
    print("FlowForge: unregistered.")


if __name__ == "__main__":
    register()
