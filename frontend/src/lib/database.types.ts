export type Json =
  | string
  | number
  | boolean
  | null
  | { [key: string]: Json | undefined }
  | Json[]

export type Database = {
  // Allows to automatically instantiate createClient with right options
  // instead of createClient<Database, { PostgrestVersion: 'XX' }>(URL, KEY)
  __InternalSupabase: {
    PostgrestVersion: "17.2"
  }
  public: {
    Tables: {
      ai_usage: {
        Row: {
          comic_id: string | null
          cost_usd: number | null
          created_at: string
          error: string | null
          id: number
          images: number | null
          input_tokens: number | null
          latency_ms: number | null
          model: string
          output_tokens: number | null
          provider: string
          request_id: string | null
          reserved_usd: number
          round_id: string | null
          settled_at: string | null
          status: Database["public"]["Enums"]["usage_status"]
          task: string
          usage_date: string
        }
        ComputedFields: never
        Insert: {
          comic_id?: string | null
          cost_usd?: number | null
          created_at?: string
          error?: string | null
          id?: never
          images?: number | null
          input_tokens?: number | null
          latency_ms?: number | null
          model: string
          output_tokens?: number | null
          provider: string
          request_id?: string | null
          reserved_usd?: number
          round_id?: string | null
          settled_at?: string | null
          status?: Database["public"]["Enums"]["usage_status"]
          task: string
          usage_date?: string
        }
        Update: {
          comic_id?: string | null
          cost_usd?: number | null
          created_at?: string
          error?: string | null
          id?: never
          images?: number | null
          input_tokens?: number | null
          latency_ms?: number | null
          model?: string
          output_tokens?: number | null
          provider?: string
          request_id?: string | null
          reserved_usd?: number
          round_id?: string | null
          settled_at?: string | null
          status?: Database["public"]["Enums"]["usage_status"]
          task?: string
          usage_date?: string
        }
        Relationships: [
          {
            foreignKeyName: "ai_usage_comic_id_fkey"
            columns: ["comic_id"]
            isOneToOne: false
            referencedRelation: "comics"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "ai_usage_round_id_fkey"
            columns: ["round_id"]
            isOneToOne: false
            referencedRelation: "public_rounds"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "ai_usage_round_id_fkey"
            columns: ["round_id"]
            isOneToOne: false
            referencedRelation: "rounds"
            referencedColumns: ["id"]
          },
        ]
      }
      app_settings: {
        Row: {
          key: string
          updated_at: string
          value: NonNullable<Json>
        }
        ComputedFields: never
        Insert: {
          key: string
          updated_at?: string
          value: NonNullable<Json>
        }
        Update: {
          key?: string
          updated_at?: string
          value?: NonNullable<Json>
        }
        Relationships: []
      }
      characters: {
        Row: {
          comic_id: string
          id: string
          name: string
          personality: string | null
          reference_image_path: string | null
          visual_descriptor: string
        }
        ComputedFields: never
        Insert: {
          comic_id: string
          id?: string
          name: string
          personality?: string | null
          reference_image_path?: string | null
          visual_descriptor: string
        }
        Update: {
          comic_id?: string
          id?: string
          name?: string
          personality?: string | null
          reference_image_path?: string | null
          visual_descriptor?: string
        }
        Relationships: [
          {
            foreignKeyName: "characters_comic_id_fkey"
            columns: ["comic_id"]
            isOneToOne: false
            referencedRelation: "comics"
            referencedColumns: ["id"]
          },
        ]
      }
      clusters: {
        Row: {
          created_at: string
          id: string
          idea_count: number
          label: string
          rank: number
          representative_ids: string[]
          round_id: string
          unique_user_count: number
        }
        ComputedFields: never
        Insert: {
          created_at?: string
          id?: string
          idea_count: number
          label: string
          rank: number
          representative_ids?: string[]
          round_id: string
          unique_user_count: number
        }
        Update: {
          created_at?: string
          id?: string
          idea_count?: number
          label?: string
          rank?: number
          representative_ids?: string[]
          round_id?: string
          unique_user_count?: number
        }
        Relationships: [
          {
            foreignKeyName: "clusters_round_id_fkey"
            columns: ["round_id"]
            isOneToOne: false
            referencedRelation: "public_rounds"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "clusters_round_id_fkey"
            columns: ["round_id"]
            isOneToOne: false
            referencedRelation: "rounds"
            referencedColumns: ["id"]
          },
        ]
      }
      comics: {
        Row: {
          budget_usd: number
          created_at: string
          id: string
          max_pages: number
          premise: string
          round_duration: string
          slug: string
          status: Database["public"]["Enums"]["comic_status"]
          story_bible: NonNullable<Json>
          story_plan: NonNullable<Json>
          style_guide: string
          title: string
        }
        ComputedFields: never
        Insert: {
          budget_usd?: number
          created_at?: string
          id?: string
          max_pages?: number
          premise: string
          round_duration?: string
          slug: string
          status?: Database["public"]["Enums"]["comic_status"]
          story_bible?: NonNullable<Json>
          story_plan?: NonNullable<Json>
          style_guide: string
          title: string
        }
        Update: {
          budget_usd?: number
          created_at?: string
          id?: string
          max_pages?: number
          premise?: string
          round_duration?: string
          slug?: string
          status?: Database["public"]["Enums"]["comic_status"]
          story_bible?: NonNullable<Json>
          story_plan?: NonNullable<Json>
          style_guide?: string
          title?: string
        }
        Relationships: []
      }
      pages: {
        Row: {
          caption: string | null
          comic_id: string
          id: string
          is_published: boolean
          layout: string
          page_number: number
          published_at: string | null
          round_id: string | null
          summary: string
          transcript: NonNullable<Json>
        }
        ComputedFields: never
        Insert: {
          caption?: string | null
          comic_id: string
          id?: string
          is_published?: boolean
          layout?: string
          page_number: number
          published_at?: string | null
          round_id?: string | null
          summary: string
          transcript?: NonNullable<Json>
        }
        Update: {
          caption?: string | null
          comic_id?: string
          id?: string
          is_published?: boolean
          layout?: string
          page_number?: number
          published_at?: string | null
          round_id?: string | null
          summary?: string
          transcript?: NonNullable<Json>
        }
        Relationships: [
          {
            foreignKeyName: "pages_comic_id_fkey"
            columns: ["comic_id"]
            isOneToOne: false
            referencedRelation: "comics"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "pages_round_id_fkey"
            columns: ["round_id"]
            isOneToOne: false
            referencedRelation: "public_rounds"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "pages_round_id_fkey"
            columns: ["round_id"]
            isOneToOne: false
            referencedRelation: "rounds"
            referencedColumns: ["id"]
          },
        ]
      }
      panels: {
        Row: {
          alt_text: string
          bubbles: NonNullable<Json>
          height: number
          id: string
          image_path: string
          page_id: string
          panel_index: number
          width: number
        }
        ComputedFields: never
        Insert: {
          alt_text: string
          bubbles?: NonNullable<Json>
          height: number
          id?: string
          image_path: string
          page_id: string
          panel_index: number
          width: number
        }
        Update: {
          alt_text?: string
          bubbles?: NonNullable<Json>
          height?: number
          id?: string
          image_path?: string
          page_id?: string
          panel_index?: number
          width?: number
        }
        Relationships: [
          {
            foreignKeyName: "panels_page_id_fkey"
            columns: ["page_id"]
            isOneToOne: false
            referencedRelation: "pages"
            referencedColumns: ["id"]
          },
        ]
      }
      profiles: {
        Row: {
          created_at: string
          display_name: string | null
          id: string
          is_banned: boolean
          role: Database["public"]["Enums"]["user_role"]
        }
        ComputedFields: never
        Insert: {
          created_at?: string
          display_name?: string | null
          id: string
          is_banned?: boolean
          role?: Database["public"]["Enums"]["user_role"]
        }
        Update: {
          created_at?: string
          display_name?: string | null
          id?: string
          is_banned?: boolean
          role?: Database["public"]["Enums"]["user_role"]
        }
        Relationships: []
      }
      rounds: {
        Row: {
          attempts: number
          closes_at: string
          comic_id: string
          id: string
          last_error: string | null
          lease_id: string | null
          locked_until: string | null
          next_attempt_at: string | null
          opens_at: string
          page_count: number
          panel_art: NonNullable<Json>
          resume_status: Database["public"]["Enums"]["round_status"] | null
          script: Json | null
          script_attempts: number
          status: Database["public"]["Enums"]["round_status"]
          target_page_number: number
          updated_at: string
          winning_cluster_id: string | null
        }
        ComputedFields: never
        Insert: {
          attempts?: number
          closes_at: string
          comic_id: string
          id?: string
          last_error?: string | null
          lease_id?: string | null
          locked_until?: string | null
          next_attempt_at?: string | null
          opens_at?: string
          page_count?: number
          panel_art?: NonNullable<Json>
          resume_status?: Database["public"]["Enums"]["round_status"] | null
          script?: Json | null
          script_attempts?: number
          status?: Database["public"]["Enums"]["round_status"]
          target_page_number: number
          updated_at?: string
          winning_cluster_id?: string | null
        }
        Update: {
          attempts?: number
          closes_at?: string
          comic_id?: string
          id?: string
          last_error?: string | null
          lease_id?: string | null
          locked_until?: string | null
          next_attempt_at?: string | null
          opens_at?: string
          page_count?: number
          panel_art?: NonNullable<Json>
          resume_status?: Database["public"]["Enums"]["round_status"] | null
          script?: Json | null
          script_attempts?: number
          status?: Database["public"]["Enums"]["round_status"]
          target_page_number?: number
          updated_at?: string
          winning_cluster_id?: string | null
        }
        Relationships: [
          {
            foreignKeyName: "rounds_comic_id_fkey"
            columns: ["comic_id"]
            isOneToOne: false
            referencedRelation: "comics"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "rounds_winning_cluster_id_fkey"
            columns: ["winning_cluster_id"]
            isOneToOne: false
            referencedRelation: "clusters"
            referencedColumns: ["id"]
          },
        ]
      }
      submissions: {
        Row: {
          body: string
          body_norm: string
          cluster_id: string | null
          created_at: string
          embedding: string | null
          id: string
          ip_hash: string | null
          moderated_at: string | null
          moderation: Json | null
          round_id: string
          status: Database["public"]["Enums"]["submission_status"]
          user_id: string
        }
        ComputedFields: never
        Insert: {
          body: string
          body_norm: string
          cluster_id?: string | null
          created_at?: string
          embedding?: string | null
          id?: string
          ip_hash?: string | null
          moderated_at?: string | null
          moderation?: Json | null
          round_id: string
          status: Database["public"]["Enums"]["submission_status"]
          user_id: string
        }
        Update: {
          body?: string
          body_norm?: string
          cluster_id?: string | null
          created_at?: string
          embedding?: string | null
          id?: string
          ip_hash?: string | null
          moderated_at?: string | null
          moderation?: Json | null
          round_id?: string
          status?: Database["public"]["Enums"]["submission_status"]
          user_id?: string
        }
        Relationships: [
          {
            foreignKeyName: "submissions_cluster_id_fkey"
            columns: ["cluster_id"]
            isOneToOne: false
            referencedRelation: "clusters"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "submissions_round_id_fkey"
            columns: ["round_id"]
            isOneToOne: false
            referencedRelation: "public_rounds"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "submissions_round_id_fkey"
            columns: ["round_id"]
            isOneToOne: false
            referencedRelation: "rounds"
            referencedColumns: ["id"]
          },
          {
            foreignKeyName: "submissions_user_id_fkey"
            columns: ["user_id"]
            isOneToOne: false
            referencedRelation: "profiles"
            referencedColumns: ["id"]
          },
        ]
      }
    }
    Views: {
      public_rounds: {
        Row: {
          closes_at: string | null
          comic_id: string | null
          id: string | null
          opens_at: string | null
          page_count: number | null
          phase: string | null
          status: Database["public"]["Enums"]["round_status"] | null
          target_page_number: number | null
        }
        ComputedFields: never
        Insert: {
          closes_at?: string | null
          comic_id?: string | null
          id?: string | null
          opens_at?: string | null
          page_count?: number | null
          phase?: never
          status?: Database["public"]["Enums"]["round_status"] | null
          target_page_number?: number | null
        }
        Update: {
          closes_at?: string | null
          comic_id?: string | null
          id?: string | null
          opens_at?: string | null
          page_count?: number | null
          phase?: never
          status?: Database["public"]["Enums"]["round_status"] | null
          target_page_number?: number | null
        }
        Relationships: [
          {
            foreignKeyName: "rounds_comic_id_fkey"
            columns: ["comic_id"]
            isOneToOne: false
            referencedRelation: "comics"
            referencedColumns: ["id"]
          },
        ]
      }
    }
    Functions: {
      ai_budget_state: {
        Args: Record<PropertyKey, never>
        Returns: {
          ai_enabled: boolean
          comic_id: string
          comic_limit: number
          comic_used: number
          daily_limit: number
          daily_used: number
        }[]
      }
      release_usage: {
        Args: { p_error?: string; p_id: number }
        Returns: boolean
      }
      reserve_budget: {
        Args: {
          p_comic_id?: string
          p_estimate: number
          p_model: string
          p_provider: string
          p_round_id?: string
          p_task: string
        }
        Returns: number
      }
      settle_usage: {
        Args: {
          p_cost: number
          p_error?: string
          p_id: number
          p_images?: number
          p_input_tokens?: number
          p_latency_ms?: number
          p_output_tokens?: number
          p_request_id?: string
        }
        Returns: boolean
      }
    }
    Enums: {
      comic_status: "draft" | "active" | "paused" | "completed"
      round_status:
        | "open"
        | "closed"
        | "reviewing"
        | "clustering"
        | "scripting"
        | "illustrating"
        | "publishing"
        | "published"
        | "no_ideas"
        | "waiting_budget"
        | "failed"
        | "cancelled"
      submission_status: "accepted" | "needs_review" | "rejected"
      usage_status: "reserved" | "settled" | "released"
      user_role: "user" | "admin"
    }
    CompositeTypes: {
      [_ in never]: never
    }
  }
}

type DatabaseWithoutInternals = Omit<Database, "__InternalSupabase">

type DefaultSchema = DatabaseWithoutInternals[Extract<keyof Database, "public">]

export type Tables<
  DefaultSchemaTableNameOrOptions extends
    | keyof (DefaultSchema["Tables"] & DefaultSchema["Views"])
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends (DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
        DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])
    : never) = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? (DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"] &
      DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Views"])[TableName] extends {
      Row: infer R
    }
    ? R
    : never
  : DefaultSchemaTableNameOrOptions extends keyof (DefaultSchema["Tables"] &
        DefaultSchema["Views"])
    ? (DefaultSchema["Tables"] &
        DefaultSchema["Views"])[DefaultSchemaTableNameOrOptions] extends {
        Row: infer R
      }
      ? R
      : never
    : never

export type TablesInsert<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends (DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never) = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Insert: infer I
    }
    ? I
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
    ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
        Insert: infer I
      }
      ? I
      : never
    : never

export type TablesUpdate<
  DefaultSchemaTableNameOrOptions extends
    | keyof DefaultSchema["Tables"]
    | { schema: keyof DatabaseWithoutInternals },
  TableName extends (DefaultSchemaTableNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"]
    : never) = never,
> = DefaultSchemaTableNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaTableNameOrOptions["schema"]]["Tables"][TableName] extends {
      Update: infer U
    }
    ? U
    : never
  : DefaultSchemaTableNameOrOptions extends keyof DefaultSchema["Tables"]
    ? DefaultSchema["Tables"][DefaultSchemaTableNameOrOptions] extends {
        Update: infer U
      }
      ? U
      : never
    : never

export type Enums<
  DefaultSchemaEnumNameOrOptions extends
    | keyof DefaultSchema["Enums"]
    | { schema: keyof DatabaseWithoutInternals },
  EnumName extends (DefaultSchemaEnumNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"]
    : never) = never,
> = DefaultSchemaEnumNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[DefaultSchemaEnumNameOrOptions["schema"]]["Enums"][EnumName]
  : DefaultSchemaEnumNameOrOptions extends keyof DefaultSchema["Enums"]
    ? DefaultSchema["Enums"][DefaultSchemaEnumNameOrOptions]
    : never

export type CompositeTypes<
  PublicCompositeTypeNameOrOptions extends
    | keyof DefaultSchema["CompositeTypes"]
    | { schema: keyof DatabaseWithoutInternals },
  CompositeTypeName extends (PublicCompositeTypeNameOrOptions extends {
    schema: keyof DatabaseWithoutInternals
  }
    ? keyof DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"]
    : never) = never,
> = PublicCompositeTypeNameOrOptions extends {
  schema: keyof DatabaseWithoutInternals
}
  ? DatabaseWithoutInternals[PublicCompositeTypeNameOrOptions["schema"]]["CompositeTypes"][CompositeTypeName]
  : PublicCompositeTypeNameOrOptions extends keyof DefaultSchema["CompositeTypes"]
    ? DefaultSchema["CompositeTypes"][PublicCompositeTypeNameOrOptions]
    : never

export const Constants = {
  public: {
    Enums: {
      comic_status: ["draft", "active", "paused", "completed"],
      round_status: [
        "open",
        "closed",
        "reviewing",
        "clustering",
        "scripting",
        "illustrating",
        "publishing",
        "published",
        "no_ideas",
        "waiting_budget",
        "failed",
        "cancelled",
      ],
      submission_status: ["accepted", "needs_review", "rejected"],
      usage_status: ["reserved", "settled", "released"],
      user_role: ["user", "admin"],
    },
  },
} as const
